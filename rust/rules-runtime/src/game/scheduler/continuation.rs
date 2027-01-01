use crate::game::artifacts::CardDefinitionExt as _;
use super::choices::{cleanup_discard_count, decision_for};
use super::turn::directed_from;
use super::types::AfterChecks;
use super::{
    PendingKind, StackEntry, StackKind, Step, apnap_order, execution, invalid_state, live,
    placement, stack, turn, validate_pending_header,
};
use crate::game::artifacts::{AbilityKind, ActivationResult, Catalog};
use crate::game::events;
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};
use crate::game::{combat, effects, sba};
use std::collections::BTreeSet;
pub(crate) fn validate_restored(catalog: &Catalog, state: &State) -> Result<(), Error> {
    combat::validate_checkpoint(catalog, state)?;
    combat::enlist::validate_restored(catalog, state)?;
    super::policies::validate_restored(state)?;
    super::turn::validate_restored_agenda(catalog, state)?;
    if catalog.schema_version() >= 6 {
        super::turn::validate_step_clock(state)?;
        super::opening::validate_round_history(state)?;
        super::opening_hand_redraw::validate_history(state, catalog)?;
    }
    super::phase_insertion::validate_restored_beginning(catalog, state)?;
    super::phase_insertion::validate_restored_extra_combats(catalog, state)?;
    events::validate_waiting_trigger_receipts(state, catalog)?;
    super::cascade::validate_history(state, catalog)?;
    super::child_cast::validate_history(state, catalog)?;
    super::runestone::validate_history(state, catalog)?;
    super::top_library_cast::validate_history(state, catalog)?;
    effects::temporary_activation::validate_journal(state, catalog)?;
    let scheduler = &state.scheduler;
    state.scheduler.validate(|seat| state.player(seat).is_ok())?;
    let turn = turn(state);
    state.player(turn.active)?;
    if !scheduler.initialized || (turn.number == 0) != (turn.step == Step::Opening) {
        return Err(invalid_state("Invalid saved turn boundary"));
    }
    if scheduler.opening.bottom.is_some()
        != scheduler.pending.as_ref().is_some_and(|pending| matches!(pending.kind, PendingKind::OpeningBottom))
    {
        return Err(invalid_state("Saved opening bottom frame has no matching grant"));
    }
    let mut ids = BTreeSet::new();
    let mut occurrences = BTreeSet::new();
    for entry in stack(state) {
        if entry.id.0 == 0 || entry.id.0 > scheduler.next_stack || !ids.insert(entry.id) {
            return Err(invalid_state("Invalid saved stack identity"));
        }
        if entry
            .trigger_occurrence
            .is_some_and(|receipt| !occurrences.insert(receipt.id))
        {
            return Err(invalid_state(
                "A trigger occurrence was placed more than once",
            ));
        }
        validate_stack_entry(catalog, state, entry)?;
        placement::validate_cast_placement(catalog, state, entry)?;
        placement::validate_stack_note(catalog, state, entry)?;
        placement::validate_trigger_declaration(catalog, state, entry)?;
        // These exact entries have been checked by their scheduler owners.
        // They do not execute ordinary authored effect instructions.
        let scheduler_owned = super::cascade::is_program(&entry.object.program)
            || super::miracle::is_entry(catalog, entry)
            || super::suspend::is_entry(catalog, entry)
            || events::player_speed::is_inherent_program(&entry.object.program)
            || entry.ward_payment.is_some();
        if scheduler_owned {
            if entry.previous_effect_result.is_some() {
                return Err(invalid_state("Scheduler-owned stack entry cannot retain an instruction result"));
            }
        } else {
            effects::validate_previous_result(state, catalog, entry)?;
        }
        placement::validate_public_announcement(catalog, state, entry)?;
    }
    if state.result().is_some() {
        if turn.priority.is_some() || scheduler.pending.is_some() || !scheduler.passes.is_empty() {
            return Err(invalid_state("Terminal game retains a pilot request"));
        }
        return Ok(());
    }
    let pending = scheduler
        .pending
        .as_ref()
        .ok_or_else(|| invalid_state("Live game has no decision"))?;
    if catalog.schema_version() > 1 && pending.issued_revision.is_none() {
        return Err(invalid_state("Saved decision lacks its issuance revision"));
    }
    validate_pending_header(state, pending)?;
    if !matches!(pending.kind, PendingKind::Runestone(_) | PendingKind::TopLibraryCast(_))
        && stack(state).iter().any(|entry| entry.targets_checked)
        && (!matches!(
            pending.kind,
            PendingKind::Effect(_) | PendingKind::Entry(_) | PendingKind::WardPayment(_)
                | PendingKind::SuspendCast { .. }
                | PendingKind::SiegeDefeat(_)
                | PendingKind::CascadeCast { .. }
                | PendingKind::MiracleCast { .. }
        )
            || stack(state)
                .iter()
                .rev()
                .skip(1)
                .any(|entry| entry.targets_checked))
    {
        return Err(invalid_state(
            "Saved resolving instruction has no matching decision",
        ));
    }
    if matches!(pending.kind, PendingKind::Priority) {
        if events::has_waiting_triggers(state) {
            return Err(invalid_state(
                "Priority cannot coexist with an unplaced trigger queue",
            ));
        }
        validate_priority(state, pending.actor)?;
    } else if turn.priority.is_some() || !scheduler.passes.is_empty() {
        return Err(invalid_state("Nonpriority request has an open pass round"));
    }
    match &pending.kind {
        PendingKind::Opening | PendingKind::OpeningBottom => {
            if turn.step != Step::Opening
                || scheduler.opening.number == 0
                || !stack(state).is_empty()
            {
                return Err(invalid_state("Opening decision does not match its round"));
            }
            let opening = &scheduler.opening;
            if let Some(cohort) = &opening.bottom {
                cohort.validate(state, pending.actor)?;
            } else if opening.remaining.first() != Some(&pending.actor) {
                return Err(invalid_state("Opening decision does not match the next seat"));
            }
            let mut seen = BTreeSet::new();
            for actor in opening.remaining.iter().chain(&opening.redrawing) {
                let player = state.player(*actor)?;
                if !player.in_game || player.kept_hand || !seen.insert(actor) {
                    return Err(invalid_state("Invalid opening round roster"));
                }
            }
        }
        PendingKind::Effect(continuation) => {
            let entry = stack(state)
                .last()
                .ok_or_else(|| invalid_state("Effect has no resolving stack item"))?;
            if !entry.targets_checked || continuation.actor() != pending.actor {
                return Err(invalid_state("Effect request changed"));
            }
            effects::validate_continuation(state, catalog, entry, continuation)?;
        }
        PendingKind::TopLibraryCast(window) => {
            super::top_library_cast::offers(state, catalog, window, pending.actor)?;
        }
        PendingKind::Runestone(window) => {
            super::runestone::offers(state, catalog, window, pending.actor)?;
        }
        PendingKind::MiracleReveal(frame) => frame.validate(state, catalog, pending.actor)?,
        PendingKind::MiracleCast { parent } => {
            super::miracle::cast_offers(state, catalog, *parent, pending.actor)?;
        }
        PendingKind::CascadeCast { parent, scan } => {
            super::cascade::decision_offers(state, catalog, *parent, *scan, pending.actor)?;
        }
        PendingKind::SiegeDefeat(decision) => {
            super::siege::offers(state, catalog, decision, pending.actor)?;
        }
        PendingKind::SuspendCast { parent } => {
            super::suspend::decision_offers(state, catalog, *parent, pending.actor)?;
        }
        PendingKind::Entry(frame) => frame.validate(catalog, state, pending.actor)?,
        PendingKind::WardPayment(request) => {
            let entry = stack(state)
                .last()
                .ok_or_else(|| invalid_state("Ward payment has no resolving trigger"))?;
            if !entry.targets_checked
                || request.payer != pending.actor
                || request.resolving != entry.id
            {
                return Err(invalid_state("Ward payment request changed"));
            }
            crate::game::actions::open_ward_payment(state, catalog, (**request).clone())?;
        }
        PendingKind::CommanderZone { request, resume } => {
            validate_check_resume(state, resume)?;
            let card = state.object(request.object)?;
            if request.owner != pending.actor
                || card.owner != request.owner
                || card.commander.is_none()
                || !card.commander_zone_pending
                || !matches!(card.zone, Zone::Exile | Zone::Graveyard)
            {
                return Err(invalid_state("Commander decision changed"));
            }
        }
        PendingKind::StateBased {
            continuation,
            resume,
        } => {
            validate_check_resume(state, resume)?;
            if sba::choice(continuation).actor() != pending.actor {
                return Err(invalid_state("State-based decision actor changed"));
            }
            sba::validate_continuation(catalog, state, &apnap_order(state), continuation)?;
        }
        PendingKind::StateBasedDestruction {
            continuation,
            resume,
        } => {
            validate_check_resume(state, resume)?;
            if sba::destruction_choice(continuation).actor != pending.actor {
                return Err(invalid_state(
                    "State-based destruction choice changed its actor",
                ));
            }
            sba::validate_destruction_continuation(
                catalog,
                state,
                &apnap_order(state),
                continuation,
            )?;
        }
        PendingKind::ManaRetention(request) => {
            super::mana_retention::offers(catalog, state, pending.actor, request)?;
        }
        PendingKind::CombatReplacement(continuation) => {
            if turn.step != Step::CombatDamage || continuation.choice().actor != pending.actor {
                return Err(invalid_state("Combat replacement decision changed"));
            }
            events::validate_damage_continuation_with_catalog(state, catalog, continuation)?;
        }
        PendingKind::TriggerOrder { request, resume } => {
            if request.actor != pending.actor || !live(state, pending.actor) {
                return Err(invalid_state("Trigger order decision changed"));
            }
            validate_check_resume(state, resume)?;
            events::validate_trigger_order(state, request)?;
            for trigger in &request.triggers {
                if occurrences.contains(&trigger.id) {
                    return Err(invalid_state(
                        "Waiting trigger order contains an already placed trigger",
                    ));
                }
                events::validate_trigger_receipt(state, catalog, trigger)?;
            }
        }
        PendingKind::TriggerTarget {
            trigger,
            remaining,
            resume,
        } => {
            validate_check_resume(state, resume)?;
            placement::validate_target_request(catalog, state, pending.actor, trigger, remaining)?;
        }
        PendingKind::CleanupDiscard { count } => {
            let expected = cleanup_discard_count(catalog, state, pending.actor)?;
            if turn.step != Step::Cleanup
                || turn.active != pending.actor
                || *count == 0
                || *count != expected
            {
                return Err(invalid_state("Cleanup discard request changed"));
            }
        }
        PendingKind::Combat { prompt, remaining } => {
            if !execution::combat_prompt_matches(state, pending.actor, *prompt, remaining) {
                return Err(invalid_state("Combat request changed"));
            }
        }
        PendingKind::Priority => {}
    }
    decision_for(catalog, state, pending)?;
    Ok(())
}

fn validate_check_resume(state: &State, resume: &AfterChecks) -> Result<(), Error> {
    match resume {
        AfterChecks::Priority { anchor } | AfterChecks::RetainedPriority { anchor }
            if turn(state).step != Step::Opening =>
        {
            state.player(*anchor)?;
            Ok(())
        }
        AfterChecks::ConcessionPriority { .. } | AfterChecks::ResolutionPriority { .. } =>
            super::stabilization::validate_priority_fence(state, resume),
        AfterChecks::Cleanup { .. } if turn(state).step == Step::Cleanup => Ok(()),
        _ => Err(invalid_state(
            "Suspended mandatory work changed its turn boundary",
        )),
    }
}

/// Validates a persisted `replacement.order` resume header across all 23
/// `ReplacementResumeKind` variants before restoring or accepting a reply.
pub(crate) fn validate_replacement_resume_target(
    state: &State,
    target: &events::ReplacementResumeTarget,
    expected_actor: SeatId,
) -> Result<(), Error> {
    if target.actor != expected_actor || !live(state, target.actor) {
        return Err(invalid_state(
            "Replacement resume target changed its live responding actor",
        ));
    }
    if target.root_event.0 == 0 || events::event_at(state, target.root_event).is_none() {
        return Err(invalid_state(
            "Replacement resume target lost its committed root event",
        ));
    }
    for selected in target.accepted.selections() {
        if selected.application.event.root != target.root_event {
            return Err(invalid_state(
                "Replacement resume history belongs to another root event",
            ));
        }
    }
    target.accepted.applied()?;
    Ok(())
}

fn validate_priority(state: &State, actor: SeatId) -> Result<(), Error> {
    let turn = turn(state);
    let passed = &state.scheduler.passes;
    if turn.priority != Some(actor)
        || !live(state, actor)
        || matches!(turn.step, Step::Opening | Step::Untap)
        || passed.contains(&actor)
        || passed.iter().collect::<BTreeSet<_>>().len() != passed.len()
        || passed.iter().any(|seat| !live(state, *seat))
    {
        return Err(invalid_state("Invalid pass round"));
    }
    for (seat, next) in passed.iter().zip(passed.iter().skip(1).chain([&actor])) {
        if directed_from(state, *seat, false).first() != Some(next) {
            return Err(invalid_state("Pass round skips a live seat"));
        }
    }
    Ok(())
}

fn validate_stack_entry(catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
    let object = &entry.object;
    if events::initiative::is_program(catalog, &object.program.card, object.program.ability.as_deref()) {
        events::initiative::validate_stack(state, catalog, entry)?;
    }
    if super::miracle::is_entry(catalog, entry) {
        return super::miracle::validate_stack(state, catalog, entry);
    }
    if super::cascade::is_program(&object.program) {
        return super::cascade::validate_stack(state, catalog, entry);
    }
    if events::player_speed::is_inherent_program(&object.program) {
        return events::player_speed::validate_stack(state, catalog, entry);
    }
    let card = catalog
        .card(&object.program.card)
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Invalid stack card definition"))?;
    if !live(state, object.controller) {
        return Err(invalid_state("Stack controller is no longer a live seat"));
    }
    let physical_spell = if object.kind == StackKind::Spell {
        let source = object
            .source
            .ok_or_else(|| invalid_state("Spell has no physical card"))?;
        let source = state.object(source)?;
        if source.zone != Zone::Stack
            || source.controller != object.controller
            || source.definition != object.program.card
        {
            return Err(invalid_state(
                "Spell source is no longer its stack incarnation",
            ));
        }
        Some(source)
    } else {
        None
    };
    if object.kind == StackKind::ActivatedAbility {
        if object.program.ability.as_deref().and_then(|id| catalog.ability(id)).is_some_and(|ability|
            matches!(ability.instructions.as_slice(), [
                crate::game::artifacts::Operation::PhaseOutEquippedCreature,
            ]))
            && events::occurrences::equipped_phasing_activation(state, entry).is_none()
        {
            return Err(invalid_state("saved equipped phasing lacks its activation attachment snapshot"));
        }
        let source = object
            .source
            .ok_or_else(|| invalid_state("Activated ability has no original source"))?;
        let temporary = object.program.ability.as_deref().is_some_and(|id|
            effects::temporary_activation::definition(catalog, id).is_some());
        let retained = if temporary {
            state.retained_object_definition(source.id) == Some(object.program.card.as_str())
                && state.recognized_incarnation(source)
        } else {
            state.card(source.id).is_some_and(|card|
                card.definition == object.program.card && source.incarnation <= card.incarnation)
        };
        if !retained {
            return Err(invalid_state(
                "Activated ability source incarnation changed",
            ));
        }
    }
    let bestow = object.kind == StackKind::Spell
        && (entry.paid_cost.as_ref().is_some_and(|paid|
            paid.declaration.cast_method == crate::game::artifacts::CastMethod::Bestow)
            || (entry.is_copy && object.source.is_some_and(|source|
                state.object(source).is_ok_and(|card|
                    card.is_bestowed() || card.bestow_reverted_on_stack()))));
    if object.kind == StackKind::Spell
        && object.source.is_some_and(|source| state.object(source).is_ok_and(|card|
            card.bestow_reverted_on_stack() && !entry.targets_checked))
    {
        return Err(invalid_state("Bestow reverted before its resolution target check"));
    }
    let instruction_count = if entry.ward_payment.is_some()
        || matches!(entry.trigger_context, events::TriggerContext::Ward { .. })
    {
        placement::validate_ward_stack(state, catalog, entry)?;
        0
    } else {
        match &object.program.ability {
            Some(id) => {
                let ability = if object.kind == StackKind::Spell
                    && id == crate::game::actions::disguise::PROGRAM
                {
                    Some(crate::game::actions::disguise::spell_program())
                } else if let Some(source) = physical_spell {
                    card.live_face_abilities(source).iter().find(|ability| ability.id == *id)
                } else {
                    card.all_face_abilities().find(|ability| ability.id == *id)
                }.or_else(|| catalog.reanimation_companion(&object.program.card, id))
                .or_else(|| placement::granted_stack_program(catalog, state, entry))
                .or_else(|| {
                    if object.kind == StackKind::ActivatedAbility {
                        effects::temporary_activation::definition(catalog, id)
                    } else { None }
                })
                .ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidArtifact,
                            "Ability is outside its stack card",
                        )
                    })?;
                if object.kind == StackKind::ActivatedAbility
                    && effects::temporary_activation::definition(catalog, id).is_some()
                {
                    effects::temporary_activation::validate_activation(state, catalog, entry, id)?;
                }
                let matches = match object.kind {
                    StackKind::Spell => {
                        use crate::game::artifacts::cast_permissions::CastMethod;
                        let overload = entry.paid_cost.as_ref().is_some_and(|paid| {
                            paid.declaration.cast_method == CastMethod::Overload
                        });
                        let cleave = entry.paid_cost.as_ref().is_some_and(|paid| {
                            paid.declaration.cast_method == CastMethod::Cleave
                        });
                        let disguise = entry.paid_cost.as_ref().is_some_and(|paid|
                            paid.declaration.cast_method == CastMethod::Disguise);
                        if disguise != (id == crate::game::actions::disguise::PROGRAM) {
                            return Err(invalid_state("Disguise cast lost its anonymous spell program"));
                        }
                        let awaken = entry.paid_cost.as_ref()
                            .is_some_and(|paid| paid.declaration.cast_method == CastMethod::Awaken);
                        matches!(ability.kind, AbilityKind::Spell) && !overload && !cleave && !awaken
                            || matches!(ability.kind, AbilityKind::AwakenedSpell { .. })
                                && (awaken || (entry.is_copy
                                    && super::placement::valid_awaken_copy(catalog, state, entry)))
                            || matches!(ability.kind, AbilityKind::OverloadedSpell { .. })
                                && overload
                            || matches!(ability.kind, AbilityKind::CleavedSpell { .. }) && cleave
                    }
                    StackKind::TriggeredAbility => {
                        matches!(ability.kind, AbilityKind::Triggered { .. })
                            || super::suspend::is_permission(ability)
                    }
                    StackKind::ActivatedAbility => matches!(&ability.kind,
                        AbilityKind::Activated { activation } if matches!(activation.result, ActivationResult::Stack)
                    ),
                };
                if !matches {
                    return Err(invalid_state("Stack operation does not match its artifact"));
                }
                if object.kind == StackKind::TriggeredAbility
                    && !entry.reflexive_body.is_empty()
                {
                    let (r_body, r_targets, r_groups) =
                        effects::reflexive_trigger_parts(&entry.reflexive_body);
                    crate::game::actions::validate_reflexive_stack_declaration(
                        entry, r_targets, r_groups,
                    )?;
                    let source_damage = r_body
                        .iter()
                        .any(crate::game::artifacts::Operation::uses_damage_source);
                    placement::validate_stack_receipt(catalog, state, entry, ability)?;
                    validate_paid_action(catalog, state, entry, ability, source_damage)?;
                    r_body.len()
                } else {
                    if ability.target_groups.iter().any(|group|
                        group.count == crate::game::artifacts::action_targets::TargetCount::OpponentsAttackedThisTurn)
                    {
                        let receipt = entry.trigger_occurrence.ok_or_else(||
                            invalid_state("attack-history targets have no triggering receipt"))?;
                        let limit = events::attack_target_limit(state, object.controller, receipt.cause)?;
                        if object.targets.len() > usize::from(limit) {
                            return Err(invalid_state("saved targets exceed distinct attacked opponents"));
                        }
                    }
                    use crate::game::artifacts::action_targets::TargetCount;
                    let instructions = if bestow {
                        let bound = crate::game::artifacts::cast_permissions::priced_spell(
                            card, ability, crate::game::artifacts::CastMethod::Bestow,
                        )?;
                        crate::game::actions::validate_stack_declaration(catalog, entry, &bound)?
                    } else if let [group] = ability.target_groups.as_slice()
                        && group.count == TargetCount::UpToSourceVerse
                    {
                        let maximum = effects::paid_verse_limit(state, entry)?;
                        let mut bound = ability.clone();
                        bound.target_groups[0].count = TargetCount::Range { minimum: 0, maximum };
                        crate::game::actions::validate_stack_declaration(catalog, entry, &bound)?
                    } else {
                        if entry.is_copy && entry.object.kind == StackKind::Spell {
                            crate::game::actions::validate_stack_declaration_with_x(
                                catalog, entry, ability, super::copied_choices::announced_x(catalog, state, entry),
                            )?
                        } else {
                            crate::game::actions::validate_stack_declaration(catalog, entry, ability)?
                        }
                    };
                    let parts = crate::game::actions::bound_mode_parts_for_entry(ability, entry)?;
                    let source_damage = parts
                        .iter()
                        .flat_map(|part| part.instructions)
                        .any(crate::game::artifacts::Operation::uses_damage_source);
                    placement::validate_stack_receipt(catalog, state, entry, ability)?;
                    validate_paid_action(catalog, state, entry, ability, source_damage)?;
                    instructions
                }
            }
            None => return Err(invalid_state("Stack object has no executable ability")),
        }
    };
    if entry.instruction > instruction_count || (!entry.targets_checked && entry.instruction != 0) {
        return Err(invalid_state("Stack instruction cursor is invalid"));
    }
    Ok(())
}

pub(crate) fn expected_source_cost(
    ability: &crate::game::artifacts::AbilityDefinition,
) -> Result<Option<(Zone, crate::game::events::PaidDepartureKind)>, Error> {
    use crate::game::artifacts::ActivationAccess;
    use crate::game::events::PaidDepartureKind;

    match &ability.kind {
        AbilityKind::Activated { activation }
            if activation.requirements.source_payment
                == Some(crate::game::artifacts::activation_requirements::ActivationSourcePayment::ReturnToOwnerHand) =>
        {
            if activation.access != ActivationAccess::BattlefieldController
                || activation.cost.discard_source
                || activation.cost.exile_source
                || activation.cost.sacrifice_source
            {
                return Err(invalid_state("Invalid source return payment"));
            }
            Ok(Some((Zone::Battlefield, PaidDepartureKind::ReturnToOwnerHand)))
        }
        AbilityKind::Activated { activation } if activation.cost.discard_source => {
            if activation.access != ActivationAccess::HandOwner
                || activation.cost.exile_source
                || activation.cost.sacrifice_source
                || activation.cost.tap_source
            {
                return Err(invalid_state(
                    "Discard-source activation uses unsupported access mode or conflicting cost",
                ));
            }
            Ok(Some((Zone::Hand, PaidDepartureKind::Discard)))
        }
        AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::CyclingHand =>
        {
            Ok(Some((Zone::Hand, PaidDepartureKind::Discard)))
        }
        AbilityKind::Activated { activation } if activation.cost.sacrifice_source => {
            Ok(Some((Zone::Battlefield, PaidDepartureKind::Sacrifice)))
        }
        AbilityKind::Activated { activation } if activation.cost.exile_source => {
            let origin = match activation.access {
                ActivationAccess::OwnGraveyard | ActivationAccess::GraveyardOwner => {
                    Zone::Graveyard
                }
                ActivationAccess::HandOwner => Zone::Hand,
                ActivationAccess::BattlefieldController => Zone::Battlefield,
                _ => {
                    return Err(invalid_state(
                        "Exile-source activation uses unsupported access mode",
                    ));
                }
            };
            Ok(Some((origin, PaidDepartureKind::Exile)))
        }
        _ => Ok(None),
    }
}

/// The closed exert price commits a single PermanentExerted occurrence after
/// all other payments. Only discoveries caused by that occurrence can intervene
/// before the activated ability announcement. Never reuse an earlier exertion.
fn has_exert_payment(
    journal: &[events::Event],
    announcement: events::EventId,
    source: crate::game::state::ObjectRef,
    payer: SeatId,
    ability: &str,
) -> bool {
    let end = journal.partition_point(|row| row.id < announcement);
    let mut next = announcement;
    let mut cause = None;
    for row in journal[..end].iter().rev() {
        if row.id.0.checked_add(1) != Some(next.0) {
            return false;
        }
        match &row.kind {
            events::EventKind::TriggerDiscovered { occurrence }
                if row.cause == Some(occurrence.cause)
                    && cause.is_none_or(|id| id == occurrence.cause) =>
            {
                cause = row.cause;
                next = row.id;
            }
            events::EventKind::PermanentExerted { permanent, controller, linked_program } => {
                return row.cause.is_none()
                    && cause.is_none_or(|id| id == row.id)
                    && *permanent == source
                    && *controller == payer
                    && linked_program == ability;
            }
            _ => return false,
        }
    }
    false
}

/// The activated action already authenticates the ability, source and seat.
/// A placement can pay only the immediately following announcement, allowing
/// only triggers discovered from this very placement between the two.
fn has_source_counter_placement(
    journal: &[events::Event],
    announcement: events::EventId,
    source: crate::game::state::ObjectRef,
    payer: SeatId,
) -> bool {
    let end = journal.partition_point(|row| row.id < announcement);
    let mut next = announcement;
    let mut cause = None;
    for row in journal[..end].iter().rev() {
        if row.id.0.checked_add(1) != Some(next.0) {
            return false;
        }
        match &row.kind {
            events::EventKind::TriggerDiscovered { occurrence }
                if row.cause == Some(occurrence.cause)
                    && cause.is_none_or(|id| id == occurrence.cause) =>
            {
                cause = row.cause;
                next = row.id;
            }
            events::EventKind::CounterPlaced { subject, counter, amount: 1, actor: Some(actor), .. } => {
                return row.cause.is_none()
                    && cause.is_none_or(|id| id == row.id)
                    && *subject == source && *actor == payer && counter == "-1/-1";
            }
            _ => return false,
        }
    }
    false
}

fn validate_paid_action(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
    ability: &crate::game::artifacts::AbilityDefinition,
    source_damage: bool,
) -> Result<(), Error> {
    use crate::game::artifacts::{
        cast_permissions::{CastMethod, CastPermission},
        cost::{CostSlotId, ObjectCost},
        selected_cost::{PayerAccess, SelectedOperation, SourceRelation},
    };
    use crate::game::events::{EventKind, PaidCounterRemoval, PaidDepartureKind};

    let announcement = entry
        .action_announcement
        .map(|event| {
            events::event_at(state, event)
                .filter(|row| placement::restored_action_matches(catalog, state, entry, &row.kind))
                .ok_or_else(|| invalid_state("Stack action lost its committed announcement"))
        })
        .transpose()?;
    if !crate::game::actions::has_route_bound_life_price(state, catalog, entry, ability) {
        crate::game::actions::validate_paid_activation_price(state, entry, ability)?;
    }
    let activated_damage = entry.object.kind == StackKind::ActivatedAbility && source_damage;
    let source_cost = expected_source_cost(ability)?;
    let cycling = source_cost == Some((Zone::Hand, PaidDepartureKind::Discard));
    let is_copy_spell = entry.object.kind == StackKind::Spell
        && entry.object.source.is_some_and(|source| {
            state
                .object(source)
                .is_ok_and(|card| card.kind == crate::game::state::ObjectKind::Copy)
        });
    let is_copied_stack_item = entry.is_copy
        && entry.action_announcement.is_none()
        && entry.paid_cost.is_none()
        && entry.note.is_none();
    let Some(paid) = &entry.paid_cost else {
        if is_copy_spell || is_copied_stack_item {
            return Ok(());
        }
        if activated_damage
            || cycling
            || ability.costs.is_some()
            || catalog.schema_version() >= 5
                && matches!(
                    entry.object.kind,
                    StackKind::Spell | StackKind::ActivatedAbility
                )
        {
            return Err(invalid_state(
                "Stack action requires its exact paid-cost receipt",
            ));
        }
        return Ok(());
    };
    let printed_ability = ability;
    let priced = if paid.declaration.cast_method == CastMethod::Harmonize {
        let definition = catalog.card(&entry.object.program.card)
            .ok_or_else(|| invalid_state("Missing Harmonize spell definition"))?;
        Some(crate::game::actions::harmonize::priced_spell(definition, ability, !paid.objects.is_empty())?)
    } else if matches!(
        paid.declaration.cast_method,
        CastMethod::WebSlinging | CastMethod::GraveyardDiscard | CastMethod::GraveyardPaid | CastMethod::JumpStart | CastMethod::Evoke
            | CastMethod::Offering | CastMethod::Sneak | CastMethod::AlternativeFixedMana
    ) {
        let definition = catalog.card(&entry.object.program.card)
            .ok_or_else(|| invalid_state("Missing paid spell definition"))?;
        Some(crate::game::artifacts::cast_permissions::priced_spell(
            definition, ability, paid.declaration.cast_method,
        )?)
    } else {
        None
    };
    let priced = if entry.object.kind == StackKind::Spell && paid.default_destination == Some(Zone::Hand) {
        let definition = catalog.card(&entry.object.program.card)
            .ok_or_else(|| invalid_state("Missing paid Buyback spell definition"))?;
        let source = entry.object.source.ok_or_else(|| invalid_state("Missing paid Buyback source"))?;
        let face = state.object(source)?.face_state();
        let price = crate::game::actions::buyback_price(catalog.schema_version(), definition, face)
            .filter(|price| price.graveyard_resolution)
            .ok_or_else(|| invalid_state("Paid Buyback has no exact printed price"))?;
        Some(price.paid_ability(priced.unwrap_or(std::borrow::Cow::Borrowed(ability)))?)
    } else {
        priced
    };
    let ability = priced.as_deref().unwrap_or(ability);
    if let Some(recipient) = paid.declaration.gift_recipient
        && (recipient == paid.payer || state.player(recipient).is_err() || entry.object.kind != StackKind::Spell)
    {
        return Err(invalid_state("restored gift promise does not name an opponent of the spell's payer"));
    }
    paid.validate_for(ability.costs.as_ref())?;
    if paid.declaration.resolution_parent.is_some() && entry.object.kind != StackKind::Spell {
        return Err(invalid_state("Resolution cast authority cannot pay an activation"));
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Paid stack action has no original source binding"))?;
    let source_matches = if entry.object.kind == StackKind::Spell {
        (paid.announced_source.id == source.id
            && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation))
            || crate::game::actions::prepared_cast::has_binding(state, catalog, entry, paid)
    } else {
        paid.announced_source == source
    };
    let action = announcement
        .ok_or_else(|| invalid_state("Paid action is missing its committed announcement"))?;
    if paid.declaration.alternative_option.is_some()
        && (!matches!(ability.kind, AbilityKind::Spell)
            || paid.declaration.cast_method != CastMethod::Printed
            || ability.costs.as_ref().and_then(crate::game::actions::supported_sacrifice_or_mana).is_none()
            || !matches!(action.kind, EventKind::SpellCast { origin: Zone::Hand, .. }))
    {
        return Err(invalid_state("Alternative cost lacks an admitted hand-cast spell declaration"));
    }
    if let AbilityKind::Activated { activation } = &ability.kind
        && activation.requirements.source_payment == Some(
            crate::game::artifacts::activation_requirements::ActivationSourcePayment::Exert,
        )
        && !has_exert_payment(events::journal(state), action.id, source, paid.payer, &ability.id)
    {
        return Err(invalid_state("Activated ability lacks its exact exert payment"));
    }
    if let AbilityKind::Activated { activation } = &ability.kind {
        if !matches!(&action.kind, EventKind::AbilityActivated { payer_cost, .. }
            if *payer_cost == paid.declaration.payer_cost)
        {
            return Err(invalid_state("activation payment witness changed"));
        }
        events::validate_payer_cost(state, catalog, action, activation.requirements.source_payment,
            activation.requirements.pay_mana_of_source_chosen_color)?;
    } else if paid.declaration.payer_cost.is_some() {
        return Err(invalid_state("activation payment witness on non-activation"));
    }
    if let AbilityKind::Activated { activation } = &ability.kind
        && activation.requirements.source_payment == Some(
            crate::game::artifacts::activation_requirements::ActivationSourcePayment::PlaceMinusOneMinusOne,
        )
        && (paid.source_payment.is_some()
            || !has_source_counter_placement(events::journal(state), action.id, source, paid.payer))
    {
        return Err(invalid_state("Activation lacks the exact source counter placement payment"));
    }
    let colored_life_payments = events::journal(state).iter()
        .filter(|row| row.id < action.id)
        .find_map(|row| match &row.kind {
            EventKind::ColoredLifeReductionPaid { spell, actor, ability, payments }
                if matches!(&action.kind, EventKind::SpellCast { .. })
                    && *spell == source && *actor == paid.payer && *ability == paid.ability =>
                Some(payments.as_slice()),
            _ => None,
        }).unwrap_or_default();
    if colored_life_payments.iter().map(|payment| &payment.authority)
        .ne(&paid.declaration.colored_life_sources)
    {
        return Err(invalid_state("Cast life reduction differs from its retained payment"));
    }
    crate::game::actions::printed_symbol::validate_receipt(state, action, paid, printed_ability.costs.as_ref())?;
    let (spent, spent_sources) = match &action.kind {
        EventKind::SpellCast {
            spent,
            spent_sources,
            origin,
            targets,
            kicker_paid,
            addons,
            ..
        } => {
            if ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some())
                && targets.len() != entry.object.targets.len()
            {
                return Err(invalid_state("Saved targets changed the cast's per-target mana count"));
            }
            if catalog.schema_version() >= 5 && *kicker_paid != paid.declaration.kicker_paid {
                return Err(invalid_state(
                    "Cast announcement differs from its paid Kicker declaration",
                ));
            }
            if catalog.schema_version() >= 6 && *addons != paid.declaration.addons {
                return Err(invalid_state(
                    "Cast announcement differs from its paid repeatable addon declaration",
                ));
            }
            if ability.costs.as_ref().is_some_and(|spec| spec.random_discard == 1) {
                events::departures::validate_random_spell_discard(
                    state, source, paid.payer, &paid.ability, action.id,
                )?;
            }
            if let Some(amount) = ability.costs.as_ref().and_then(|cost| cost.kicker_life)
                && *kicker_paid
            {
                let life = paid.activation_price.and_then(|price| price.life_payment)
                    .filter(|event| *event < action.id)
                    .and_then(|event| events::event_at(state, event))
                    .ok_or_else(|| invalid_state("Kicker life payment lacks its committed debit"))?;
                if !matches!(life.kind, EventKind::LifeChanged { seat, delta }
                        if seat == paid.payer && delta < 0 && delta.unsigned_abs() == amount)
                    || !life.cause.and_then(|id| events::event_at(state, id)).is_some_and(|row|
                        row.id < life.id && row.kind.matches_cast_arrival(*origin, paid.announced_source, source))
                {
                    return Err(invalid_state("Kicker debit differs from its source, payer or price"));
                }
            }
            crate::game::actions::validate_cast_method_receipt(
                state, catalog, entry, printed_ability, *origin,
            )?;
            (spent, spent_sources)
        }
        EventKind::AbilityActivated { spent, spent_sources, .. } => (spent, spent_sources),
        _ => {
            return Err(invalid_state(
                "Paid action is missing its announced mana receipt",
            ));
        }
    };
    if !source_matches
        || paid.payer != entry.object.controller
        || paid.ability != ability.id
        || paid.mana_spent != *spent
        || (crate::game::actions::uses_native_mana_receipts(state)
            && paid.spent_sources != *spent_sources)
        || activated_damage && paid.source_damage.is_none()
        || cycling && paid.source_payment.is_none()
        || catalog.schema_version() >= 5 && source_cost.is_some() && paid.source_payment.is_none()
    {
        return Err(invalid_state(
            "Stack payment differs from its announce binding",
        ));
    }
    let authored_loyalty_x = ability.costs.as_ref().is_some_and(|price| price.loyalty_x);
    if let EventKind::AbilityActivated { loyalty_x, .. } = &action.kind
        && (*loyalty_x != paid.declaration.announced_x.filter(|_| authored_loyalty_x)
            || loyalty_x.is_some() != authored_loyalty_x)
    {
        return Err(invalid_state("Loyalty X differs from its committed announcement"));
    }
    if let EventKind::AbilityActivated { channel_x, .. } = &action.kind {
        let authored_channel_x = crate::game::effects::admission::is_hand_channel_damage_x(ability);
        if *channel_x != paid.declaration.announced_x.filter(|_| authored_channel_x)
            || channel_x.is_some() != authored_channel_x
        {
            return Err(invalid_state("Channel X differs from its committed activation"));
        }
    }
    let counter_cost = match &ability.kind {
        AbilityKind::Activated { activation } if ability.costs.as_ref().is_some_and(|c| c.loyalty_x) => {
            let amount = paid.declaration.announced_x.ok_or_else(|| invalid_state("Missing announced loyalty"))?;
            if activation.cost.loyalty_delta != Some(0) || activation.requirements.source_counter.is_some() {
                return Err(invalid_state("Inconsistent loyalty price"));
            }
            (amount > 0).then_some(crate::game::artifacts::activation_requirements::SourceCounterCost {
                counter: crate::game::artifacts::CounterKind::Loyalty, amount, any_kind: false,
            })
        }
        AbilityKind::Activated { activation } => activation.requirements.source_counter.or_else(|| {
            let delta = activation.cost.loyalty_delta.filter(|delta| *delta < 0)?;
            Some(crate::game::artifacts::activation_requirements::SourceCounterCost {
                counter: crate::game::artifacts::CounterKind::Loyalty,
                amount: delta.unsigned_abs(),
                any_kind: false,
            })
        }),
        _ => None,
    };
    match (counter_cost, paid.counter) {
        (None, None) => {}
        (Some(cost), Some(receipt))
            if (receipt.object, receipt.counter, receipt.amount)
                == (paid.announced_source, cost.counter, cost.amount)
                && receipt.removal < action.id =>
        {
            events::validate_paid_counter_removal(
                state,
                receipt.removal,
                &PaidCounterRemoval {
                    payer: paid.payer,
                    ability: paid.ability.clone(),
                    slot: CostSlotId::SOURCE,
                    subject: receipt.object,
                    counter: receipt.counter,
                    amount: receipt.amount,
                },
            )?;
        }
        _ => {
            return Err(invalid_state(
                "Stack counter payment differs from its authored price",
            ));
        }
    }
    for choice in &paid.objects {
        if catalog.schema_version() >= 5 && choice.departure_event >= action.id {
            return Err(invalid_state(
                "Paid object departure must precede announcement",
            ));
        }
        let authored = ability.costs.as_ref().and_then(|cost|
            cost.object_with_kicker(choice.slot, paid.declaration.kicker_paid));
        let resolved = if matches!(authored, Some(ObjectCost::Alternative { .. })) {
            let (object, _) = ability.costs.as_ref()
                .and_then(crate::game::actions::supported_sacrifice_or_mana)
                .ok_or_else(|| invalid_state("Unrecognized alternative sacrifice receipt"))?;
            if paid.declaration.alternative_option != Some(0) {
                return Err(invalid_state("Mana alternative cannot have paid object receipts"));
            }
            Some(object)
        } else {
            authored
        };
        let receipt = match resolved {
            None if ability.costs.as_ref().and_then(|cost| cost.squad_discard_slot()) == Some(choice.slot) => {
                let receipt = events::paid_selected_departure(
                    state, choice.object, choice.departure_event, paid.payer, &paid.ability,
                    choice.slot, choice.occurrence, PaidDepartureKind::Discard,
                )?;
                if choice.tap_paid || choice.object.id == paid.announced_source.id
                    || receipt.before.origin != Zone::Hand || receipt.before.owner != paid.payer
                    || receipt.before.discard_actor != Some(paid.payer)
                {
                    return Err(invalid_state("squad discard receipt differs from its original hand occurrence"));
                }
                receipt
            }
            Some(ObjectCost::Discard) => {
                if choice.tap_paid {
                    return Err(invalid_state(
                        "Discard cost receipt cannot be a tap payment",
                    ));
                }
                events::paid_departure(
                    state,
                    choice.object,
                    choice.departure_event,
                    paid.payer,
                    &paid.ability,
                    choice.slot,
                    PaidDepartureKind::Discard,
                )?
            }
            Some(ObjectCost::Sacrifice { .. }) => {
                if choice.tap_paid {
                    return Err(invalid_state(
                        "Sacrifice cost receipt cannot be a tap payment",
                    ));
                }
                events::paid_departure(
                    state,
                    choice.object,
                    choice.departure_event,
                    paid.payer,
                    &paid.ability,
                    choice.slot,
                    PaidDepartureKind::Sacrifice,
                )?
            }
            Some(ObjectCost::RemoveCounter {
                source_relation,
                include_suspended_exile,
                ..
            }) => {
                if choice.tap_paid {
                    return Err(invalid_state(
                        "Counter removal cost receipt must not be marked tap-paid",
                    ));
                }
                if *source_relation == SourceRelation::Another
                    && choice.object.id == paid.announced_source.id
                {
                    return Err(invalid_state(
                        "Counter removal cost cannot pay with the source card itself",
                    ));
                }
                let cause = events::CounterPaymentCause {
                    payer: paid.payer,
                    ability: paid.ability.clone(),
                    slot: choice.slot,
                };
                match events::event_at(state, choice.departure_event).map(|row| &row.kind) {
                    Some(events::EventKind::CounterRemoved {
                        subject,
                        counter,
                        amount,
                        payment: Some(actual_cause),
                        actor: None,
                    }) if *subject == choice.object && *amount > 0 && actual_cause == &cause
                        && (!*include_suspended_exile
                            || (*amount == 1 && counter == events::counter_name(crate::game::artifacts::CounterKind::Time))) => {
                        continue;
                    }
                    _ => {
                        return Err(invalid_state(
                            "Counter removal cost receipt does not match its committed event",
                        ));
                    }
                }
            }
            Some(ObjectCost::RevealCreature { colorless }) => {
                if choice.tap_paid || choice.departure_event >= action.id {
                    return Err(invalid_state("Creature reveal must precede its own cast"));
                }
                events::revealed_payment::verify(state, paid, *choice, *colorless)?;
                continue;
            }
            Some(ObjectCost::Blight { amount, .. } | ObjectCost::CounterPlacement { amount, .. }) => {
                if choice.tap_paid {
                    return Err(invalid_state(
                        "Counter cost receipt must not be marked tap-paid",
                    ));
                }
                match events::event_at(state, choice.departure_event).map(|row| &row.kind) {
                    Some(events::EventKind::CounterPlaced {
                        subject,
                        counter,
                        amount: placed,
                        actor,
                        ..
                    }) if *subject == choice.object
                        && *actor == Some(paid.payer)
                        && counter == "-1/-1"
                        && *placed == *amount =>
                    {
                        continue;
                    }
                    _ => {
                        return Err(invalid_state(
                            "Counter cost receipt does not match its committed counter placement",
                        ));
                    }
                }
            }
            Some(
                cost @ (ObjectCost::Selected { .. }
                | ObjectCost::TapOther { .. }
                | ObjectCost::TapMultiple { .. }
                | ObjectCost::ExileFromGraveyard { .. }
                | ObjectCost::DiscardMultiple { .. }),
            ) => {
                let term = cost.to_selected_cost().ok_or_else(|| {
                    invalid_state("Object cost could not be normalized to a selected cost")
                })?;
                term.validate()
                    .map_err(|_| invalid_state("Selected cost term is invalid"))?;
                if term.source_relation == SourceRelation::Another
                    && choice.object.id == paid.announced_source.id
                {
                    return Err(invalid_state(
                        "Selected cost cannot pay with the source card itself",
                    ));
                }
                let expects_tap = term.operation == SelectedOperation::Tap;
                if choice.tap_paid != expects_tap {
                    return Err(invalid_state(
                        "Selected cost receipt tap flag differs from its authored operation",
                    ));
                }
                if expects_tap {
                    events::validate_selected_tap_payment(
                        state,
                        choice.departure_event,
                        choice.object,
                        paid.payer,
                        &paid.ability,
                        choice.slot,
                        choice.occurrence,
                    )?;
                    continue;
                }
                let kind = match term.operation {
                    SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
                    SelectedOperation::Discard => PaidDepartureKind::Discard,
                    SelectedOperation::Exile => PaidDepartureKind::Exile,
                    SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
                    SelectedOperation::Tap => unreachable!("handled above"),
                };
                let receipt = events::paid_selected_departure(
                    state,
                    choice.object,
                    choice.departure_event,
                    paid.payer,
                    &paid.ability,
                    choice.slot,
                    choice.occurrence,
                    kind,
                )?;
                if let Some(history) = term.predicate.as_ref().and_then(|p| p.damage_history)
                    && !crate::game::actions::matches_damage_history_before(
                        state, choice.object, paid.payer, history, Some(choice.departure_event),
                    )
                {
                    return Err(invalid_state("Selected payment lacks its prior damage history"));
                }
                if receipt.before.origin != term.access.zone() {
                    return Err(invalid_state(
                        "Selected cost departure originated outside its authored payer zone",
                    ));
                }
                match term.access {
                    PayerAccess::ControlledBattlefield
                        if receipt.before.controller != paid.payer =>
                    {
                        return Err(invalid_state(
                            "Selected battlefield payment did not belong to the payer",
                        ));
                    }
                    PayerAccess::OwnHand if receipt.before.owner != paid.payer => {
                        return Err(invalid_state(
                            "Selected hand payment did not belong to the payer",
                        ));
                    }
                    PayerAccess::OwnGraveyard
                        if receipt.before.owner != paid.payer
                            || receipt.before.physical.is_none() =>
                    {
                        return Err(invalid_state(
                            "Selected graveyard payment must be a physical card owned by the payer",
                        ));
                    }
                    _ => {}
                }
                if kind == PaidDepartureKind::Exile && receipt.destination != Zone::Exile {
                    return Err(invalid_state(
                        "Selected exile payment did not move the card to exile",
                    ));
                }
                receipt
            }
            Some(ObjectCost::LifePayment { .. } | ObjectCost::AnnouncedXLife) => {
                return Err(invalid_state(
                    "Life payment cost cannot be paid with an object departure",
                ));
            }
            Some(ObjectCost::Alternative { .. }) => {
                return Err(invalid_state(
                    "Alternative additional cost continuation is not yet supported",
                ));
            }
            None if paid.declaration.cast_method == CastMethod::Escape => {
                let escape_term = catalog
                    .card(&entry.object.program.card)
                    .and_then(|card| {
                        card.abilities.iter().find_map(|def| match &def.kind {
                            AbilityKind::CastPermission {
                                permission: permission @ CastPermission::Escape { .. },
                            } => permission.escape_exile_term(),
                            _ => None,
                        })
                    })
                    .filter(|term| term.is_escape_graveyard_exile())
                    .ok_or_else(|| {
                        invalid_state(
                            "Escape departure does not match an authored Escape exile cost",
                        )
                    })?;
                if choice.tap_paid || choice.object.id == paid.announced_source.id {
                    return Err(invalid_state(
                        "Escape exile payment must be a distinct non-tap graveyard card",
                    ));
                }
                let receipt = events::paid_selected_departure(
                    state,
                    choice.object,
                    choice.departure_event,
                    paid.payer,
                    &paid.ability,
                    choice.slot,
                    choice.occurrence,
                    PaidDepartureKind::Exile,
                )?;
                if receipt.before.origin != escape_term.access.zone()
                    || receipt.before.owner != paid.payer
                    || receipt.before.physical.is_none()
                    || receipt.destination != Zone::Exile
                {
                    return Err(invalid_state(
                        "Escape exile departure did not exile a physical own graveyard card",
                    ));
                }
                receipt
            }
            None => {
                return Err(invalid_state(
                    "Paid departure does not name a committed price slot",
                ));
            }
        };
        if choice.object == paid.announced_source
            && (receipt.before.definition != entry.object.program.card
                || paid
                    .source_damage
                    .is_some_and(|damage| receipt.damage_source() != Some(damage)))
        {
            return Err(invalid_state(
                "Paid selection changed its original source facts",
            ));
        }
    }
    let waterbend = match &ability.kind {
        AbilityKind::Activated { activation } => activation.requirements.waterbend
            .map(|bound| (bound, activation.cost.tap_source)),
        _ => None,
    };
    let announced_waterbend = match &action.kind {
        EventKind::AbilityActivated { waterbend, .. } => waterbend.as_ref(),
        _ => None,
    };
    if announced_waterbend != paid.declaration.waterbend.as_ref() {
        return Err(invalid_state("Waterbend receipt differs from the announced price or tap events"));
    }
    match (waterbend, &paid.declaration.waterbend) {
        (None, None) => {}
        (Some((bound, reserve_source)), Some(price)) => {
            let spent: u64 = paid.mana_spent.into_iter().map(u64::from).sum();
            if catalog.schema_version() < 6
                || price.taps.len() > usize::from(bound)
                || spent + price.taps.len() as u64 != u64::from(price.adjusted_generic)
            {
                return Err(invalid_state("Waterbend payment does not cover the locked price"));
            }
            let mut seen = std::collections::BTreeSet::new();
            let mut previous = None;
            for (occurrence, &(object, event)) in price.taps.iter().enumerate() {
                if !seen.insert(object.id) || (reserve_source && object == paid.announced_source)
                    || event >= action.id || previous.is_some_and(|earlier| earlier >= event)
                {
                    return Err(invalid_state("Invalid Waterbend payment order or subject"));
                }
                previous = Some(event);
                events::validate_selected_tap_payment(
                    state, event, object, paid.payer, &paid.ability, CostSlotId::WATERBEND, occurrence as u16,
                )?;
                use crate::game::artifacts::CardType;
                if !matches!(
                    events::event_at(state, event).map(|record| &record.kind),
                    Some(EventKind::TapChanged { before, .. })
                        if before.has_type(CardType::Artifact) || before.has_type(CardType::Creature)
                ) {
                    return Err(invalid_state("Waterbend tap lacks eligible prior characteristics"));
                }
            }
        }
        _ => return Err(invalid_state("Waterbend price and paid declaration disagree")),
    }
    if !paid.declaration.conspire_paid.is_empty() {
        if catalog.schema_version() < 6 {
            return Err(invalid_state("Conspire payment requires schema version 6"));
        }
        let spec = ability
            .costs
            .as_ref()
            .ok_or_else(|| invalid_state("Conspire payment lacks an authored CostSpec"))?;
        let mut occ: u16 = 0;
        for payment in &paid.declaration.conspire_paid {
            if !spec
                .conspire
                .iter()
                .any(|entry| entry.instance_id == payment.instance_id)
            {
                return Err(invalid_state(
                    "Conspire payment names an unauthored instance_id",
                ));
            }
            for &creature in &payment.creatures {
                let matched = events::journal(state).iter().any(|ev| {
                    ev.id < action.id
                        && events::validate_selected_tap_payment(
                            state,
                            ev.id,
                            creature,
                            paid.payer,
                            &paid.ability,
                            CostSlotId::CONSPIRE_TAP,
                            occ,
                        )
                        .is_ok()
                });
                if !matched {
                    return Err(invalid_state(
                        "Conspire tap payment lacks a matching pre-announcement tap event",
                    ));
                }
                occ = occ.checked_add(1).ok_or_else(|| {
                    invalid_state("Conspire tap payment occurrence overflow")
                })?;
            }
        }
    }
    if let Some(bargain_obj) = paid.declaration.bargain_sacrifice {
        if catalog.schema_version() < 6 {
            return Err(invalid_state("Bargain sacrifice requires schema version 6"));
        }
        if !ability.costs.as_ref().is_some_and(|spec| spec.has_bargain()) {
            return Err(invalid_state(
                "Bargain sacrifice lacks an authored BargainCostSpec",
            ));
        }
        let matched = events::journal(state).iter().any(|ev| {
            ev.id < action.id
                && events::paid_selected_departure(
                    state,
                    bargain_obj,
                    ev.id,
                    paid.payer,
                    &paid.ability,
                    CostSlotId::BARGAIN_SACRIFICE,
                    0,
                    PaidDepartureKind::Sacrifice,
                )
                .is_ok_and(|receipt| {
                    receipt.before.origin == Zone::Battlefield
                        && receipt.before.controller == paid.payer
                })
        });
        if !matched {
            return Err(invalid_state(
                "Bargain sacrifice lacks a matching pre-announcement sacrifice event",
            ));
        }
    }
    if !paid.declaration.casualty_paid.is_empty() {
        if catalog.schema_version() < 6 {
            return Err(invalid_state("Casualty sacrifice requires schema version 6"));
        }
        let spec = ability
            .costs
            .as_ref()
            .ok_or_else(|| invalid_state("Casualty sacrifice lacks an authored CostSpec"))?;
        for (occ_idx, payment) in paid.declaration.casualty_paid.iter().enumerate() {
            if !spec
                .casualty
                .iter()
                .any(|entry| entry.instance_id == payment.instance_id)
            {
                return Err(invalid_state(
                    "Casualty sacrifice names an unauthored instance_id",
                ));
            }
            let occ = u16::try_from(occ_idx)
                .map_err(|_| invalid_state("Casualty sacrifice occurrence overflow"))?;
            let matched = events::journal(state).iter().any(|ev| {
                ev.id < action.id
                    && events::paid_selected_departure(
                        state,
                        payment.creature,
                        ev.id,
                        paid.payer,
                        &paid.ability,
                        CostSlotId::CASUALTY_SACRIFICE,
                        occ,
                        PaidDepartureKind::Sacrifice,
                    )
                    .is_ok_and(|receipt| {
                        receipt.before.origin == Zone::Battlefield
                            && receipt.before.controller == paid.payer
                    })
            });
            if !matched {
                return Err(invalid_state(
                    "Casualty sacrifice lacks a matching pre-announcement sacrifice event",
                ));
            }
        }
    }
    let _ = crate::game::actions::ninjutsu::validate_paid_ninjutsu_return(
        state, catalog, entry, ability, paid, action.id,
    )?;
    crate::game::actions::splice::validate_paid_splice(
        state, catalog, entry, ability, paid, action.id,
    )?;
    if let Some(payment) = paid.source_payment {
        if catalog.schema_version() >= 5 && payment.departure_event >= action.id {
            return Err(invalid_state(
                "Paid source departure must precede announcement",
            ));
        }
        let (origin, kind) = source_cost.ok_or_else(|| {
            invalid_state("Paid departure does not match an authored source cost")
        })?;
        let receipt = events::paid_departure(
            state,
            payment.object,
            payment.departure_event,
            paid.payer,
            &paid.ability,
            payment.slot,
            kind,
        )?;
        if receipt.before.origin != origin || receipt.before.definition != entry.object.program.card
        {
            return Err(invalid_state("Paid departure changed the source binding"));
        }
        if cycling && let AbilityKind::Activated { activation } = &ability.kind
            && activation.cost.life_payment > 0
        {
            let paid_life = events::journal(state).iter().filter(|event| {
                event.id < payment.departure_event && matches!(&event.kind,
                    EventKind::ActivationLifePaid { seat, source, ability, amount }
                        if *seat == paid.payer && *source == payment.object
                            && ability == &paid.ability && *amount == activation.cost.life_payment)
            }).count();
            if paid_life != 1 {
                return Err(invalid_state("Cycling lacks its exact pre-discard life payment"));
            }
        }
        if paid
            .source_damage
            .is_some_and(|damage| receipt.damage_source() != Some(damage))
        {
            return Err(invalid_state(
                "Paid damage source differs from its pre-cost receipt",
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::expected_source_cost;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, ManaCost,
    };
    use crate::game::events::PaidDepartureKind;
    use crate::game::state::Zone;

    fn exile_source_ability(access: ActivationAccess) -> AbilityDefinition {
        AbilityDefinition {
            id: "test:exile_source".to_string(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: true,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn exile_source_origin_tracks_activation_access_and_fails_closed() {
        assert_eq!(
            expected_source_cost(&exile_source_ability(ActivationAccess::OwnGraveyard))
                .expect("own graveyard exile_source should be accepted"),
            Some((Zone::Graveyard, PaidDepartureKind::Exile)),
        );
        assert_eq!(
            expected_source_cost(&exile_source_ability(ActivationAccess::GraveyardOwner))
                .expect("graveyard owner exile_source should be accepted"),
            Some((Zone::Graveyard, PaidDepartureKind::Exile)),
        );
        assert_eq!(
            expected_source_cost(&exile_source_ability(
                ActivationAccess::BattlefieldController,
            ))
            .expect("battlefield controller exile_source should be accepted"),
            Some((Zone::Battlefield, PaidDepartureKind::Exile)),
        );
        assert!(expected_source_cost(&exile_source_ability(ActivationAccess::ExileOwner)).is_err());
        assert_eq!(
            expected_source_cost(&exile_source_ability(ActivationAccess::HandOwner))
                .expect("hand owner exile_source should be accepted"),
            Some((Zone::Hand, PaidDepartureKind::Exile)),
        );
    }

    #[test]
    fn source_counter_placement_receipt_rejects_stale_wrong_and_missing_payments() {
        use crate::game::events::{Event, EventId, EventKind};
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let source = ObjectRef { id: ObjectId(34), incarnation: 2 };
        let row = Event {
            id: EventId(41), cause: None,
            kind: EventKind::CounterPlaced {
                subject: source, counter: "-1/-1".into(), amount: 1, actor: Some(SeatId(0)), was_creature: Some(true),
                recipient_controller: None,
            },
        };
        let accepts = |event: &Event, object, actor, id| {
            super::has_source_counter_placement(std::slice::from_ref(event), EventId(id), object, SeatId(actor))
        };
        assert!(accepts(&row, source, 0, 42));
        assert!(!accepts(&row, source, 0, 43));
        assert!(!accepts(&row, source, 1, 42));
        assert!(!accepts(&row, ObjectRef { incarnation: 3, ..source }, 0, 42));
        for (counter, amount, actor) in [
            ("+1/+1", 1, Some(SeatId(0))), ("-1/-1", 2, Some(SeatId(0))), ("-1/-1", 1, None),
        ] {
            let mut bad = row.clone();
            bad.kind = EventKind::CounterPlaced { subject: source, counter: counter.into(), amount, actor, was_creature: Some(true), recipient_controller: None, };
            assert!(!accepts(&bad, source, 0, 42));
        }
        assert!(!super::has_source_counter_placement(&[], EventId(42), source, SeatId(0)));
    }

    #[test]
    fn exert_receipt_binds_payer_incarnation_and_announcement() {
        use crate::game::events::{Event, EventId, EventKind};
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let source = ObjectRef { id: ObjectId(34), incarnation: 2 };
        let event = Event {
            id: EventId(41),
            cause: None,
            kind: EventKind::PermanentExerted {
                permanent: source,
                controller: SeatId(0),
                linked_program: "card:activate:a".into(),
            },
        };
        let journal = [event];
        let valid = |id, object, seat, program| {
            super::has_exert_payment(&journal, EventId(id), object, SeatId(seat), program)
        };
        assert!(valid(42, source, 0, "card:activate:a"));
        assert!(!valid(41, source, 0, "card:activate:a"));
        assert!(!valid(43, source, 0, "card:activate:a"));
        assert!(!valid(42, source, 1, "card:activate:a"));
        assert!(!valid(42, source, 0, "card:activate:b"));
        let later = ObjectRef { incarnation: 3, ..source };
        assert!(!valid(42, later, 0, "card:activate:a"));
        assert!(!super::has_exert_payment(&[], EventId(42), source, SeatId(0), "card:activate:a"));
    }

    #[test]
    fn source_return_receipt_requires_battlefield_origin() {
        use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
        let mut ab = exile_source_ability(ActivationAccess::BattlefieldController);
        if let AbilityKind::Activated { activation } = &mut ab.kind {
            activation.requirements.source_payment = Some(ActivationSourcePayment::ReturnToOwnerHand);
        }
        assert!(expected_source_cost(&ab).is_err());
        if let AbilityKind::Activated { activation } = &mut ab.kind {
            activation.cost.exile_source = false;
        }
        assert_eq!(expected_source_cost(&ab).unwrap(), Some((Zone::Battlefield, crate::game::events::PaidDepartureKind::ReturnToOwnerHand)));
        if let AbilityKind::Activated { activation } = &mut ab.kind {
            activation.access = ActivationAccess::OwnGraveyard;
        }
        assert!(expected_source_cost(&ab).is_err());
    }

    #[test]
    fn discard_source_origin_requires_hand_owner_and_no_conflict() {
        let mut hand_discard = exile_source_ability(ActivationAccess::HandOwner);
        if let AbilityKind::Activated { activation } = &mut hand_discard.kind {
            activation.cost.exile_source = false;
            activation.cost.discard_source = true;
        }
        assert_eq!(
            expected_source_cost(&hand_discard)
                .expect("hand owner discard_source should be accepted"),
            Some((Zone::Hand, PaidDepartureKind::Discard)),
        );

        for bad_access in [
            ActivationAccess::CyclingHand,
            ActivationAccess::BattlefieldController,
            ActivationAccess::GraveyardOwner,
            ActivationAccess::ExileOwner,
        ] {
            let mut bad = hand_discard.clone();
            if let AbilityKind::Activated { activation } = &mut bad.kind {
                activation.access = bad_access;
            }
            assert!(expected_source_cost(&bad).is_err());
        }

        let mut conflict = hand_discard;
        if let AbilityKind::Activated { activation } = &mut conflict.kind {
            activation.cost.exile_source = true;
        }
        assert!(expected_source_cost(&conflict).is_err());
    }
}
