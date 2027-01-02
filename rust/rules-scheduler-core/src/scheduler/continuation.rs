#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::host::SchedulerCoreHost;
use super::choices::{cleanup_discard_count, decision_for};
use super::types::AfterChecks;
use super::{
    PendingKind, StackEntry, StackKind, Step, apnap_order, execution, invalid_state, live,
    placement, stack, turn, validate_pending_header,
};
use crate::game::artifacts::{AbilityKind, ActivationResult, Catalog};
use crate::game::events;
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};
use std::collections::BTreeSet;

pub fn validate_restored(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
) -> Result<(), Error> {
    host.combat_validate_checkpoint(catalog, state)?;
    host.combat_enlist_validate_restored(catalog, state)?;
    super::policies::validate_restored(host, state)?;
    host.flow_turn_validate_restored_agenda(catalog, state)?;
    if catalog.schema_version() >= 6 {
        host.flow_turn_validate_step_clock(state)?;
        host.flow_opening_validate_round_history(state)?;
        host.flow_opening_redraw_validate_history(state, catalog)?;
    }
    host.flow_phase_validate_restored_beginning(catalog, state)?;
    host.flow_phase_validate_restored_extra_combats(catalog, state)?;
    host.events_validate_waiting_trigger_receipts(state, catalog)?;
    host.flow_cascade_validate_history(state, catalog)?;
    host.flow_child_cast_validate_history(state, catalog)?;
    host.flow_runestone_validate_history(state, catalog)?;
    host.flow_top_library_validate_history(state, catalog)?;
    host.effects_temporary_activation_validate_journal(state, catalog)?;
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
        validate_stack_entry(host, catalog, state, entry)?;
        placement::validate_cast_placement(host, catalog, state, entry)?;
        placement::validate_stack_note(host, catalog, state, entry)?;
        placement::validate_trigger_declaration(host, catalog, state, entry)?;
        let scheduler_owned = host.flow_cascade_is_program(&entry.object.program)
            || host.flow_miracle_is_entry(catalog, entry)
            || host.flow_suspend_is_entry(catalog, entry)
            || host.events_player_speed_is_inherent_program(&entry.object.program)
            || entry.ward_payment.is_some();
        if scheduler_owned {
            if entry.previous_effect_result.is_some() {
                return Err(invalid_state("Scheduler-owned stack entry cannot retain an instruction result"));
            }
        } else {
            host.effects_validate_previous_result(state, catalog, entry)?;
        }
        placement::validate_public_announcement(host, catalog, state, entry)?;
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
        if host.events_has_waiting_triggers(state) {
            return Err(invalid_state(
                "Priority cannot coexist with an unplaced trigger queue",
            ));
        }
        validate_priority(host, state, pending.actor)?;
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
            if opening.bottom.is_some() {
                host.flow_opening_validate_bottom(state, pending.actor)?;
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
            if !entry.targets_checked || host.effects_continuation_actor(continuation) != pending.actor {
                return Err(invalid_state("Effect request changed"));
            }
            host.effects_validate_continuation(state, catalog, entry, continuation)?;
        }
        PendingKind::TopLibraryCast(window) => {
            host.flow_top_library_offers(state, catalog, window, pending.actor)?;
        }
        PendingKind::Runestone(window) => {
            host.flow_runestone_offers(state, catalog, window, pending.actor)?;
        }
        PendingKind::MiracleReveal(frame) => {
            host.flow_miracle_reveal_offers(&frame.request, state, catalog, pending.actor)?;
        }
        PendingKind::MiracleCast { parent } => {
            host.flow_miracle_cast_offers(state, catalog, *parent, pending.actor)?;
        }
        PendingKind::CascadeCast { parent, scan } => {
            host.flow_cascade_decision_offers(state, catalog, *parent, *scan, pending.actor)?;
        }
        PendingKind::SiegeDefeat(decision) => {
            host.flow_siege_offers(state, catalog, decision, pending.actor)?;
        }
        PendingKind::SuspendCast { parent } => {
            host.flow_suspend_decision_offers(state, catalog, *parent, pending.actor)?;
        }
        PendingKind::Entry(frame) => {
            host.flow_entry_offers(frame, catalog, state, pending.actor)?;
        }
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
            host.actions_open_ward_payment(state, catalog, request)?;
        }
        PendingKind::CommanderZone { request, resume } => {
            validate_check_resume(host, state, resume)?;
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
            validate_check_resume(host, state, resume)?;
            if host.sba_choice(catalog, state, continuation)?.actor() != pending.actor {
                return Err(invalid_state("State-based decision actor changed"));
            }
            host.sba_validate_continuation(catalog, state, continuation)?;
        }
        PendingKind::StateBasedDestruction {
            continuation,
            resume,
        } => {
            validate_check_resume(host, state, resume)?;
            if host.sba_destruction_choice(catalog, state, continuation)?.actor != pending.actor {
                return Err(invalid_state(
                    "State-based destruction choice changed its actor",
                ));
            }
            host.sba_validate_destruction_continuation(catalog, state, continuation)?;
        }
        PendingKind::ManaRetention(request) => {
            host.flow_mana_retention_offers(catalog, state, pending.actor, request)?;
        }
        PendingKind::CombatReplacement(continuation) => {
            if turn.step != Step::CombatDamage || continuation.choice().actor != pending.actor {
                return Err(invalid_state("Combat replacement decision changed"));
            }
            host.events_validate_damage_continuation(state, catalog, continuation)?;
        }
        PendingKind::TriggerOrder { request, resume } => {
            if request.actor != pending.actor || !live(state, pending.actor) {
                return Err(invalid_state("Trigger order decision changed"));
            }
            validate_check_resume(host, state, resume)?;
            host.events_validate_trigger_order(state, catalog, request)?;
            for trigger in &request.triggers {
                if occurrences.contains(&trigger.id) {
                    return Err(invalid_state(
                        "Waiting trigger order contains an already placed trigger",
                    ));
                }
                host.events_validate_trigger_receipt(state, catalog, trigger)?;
            }
        }
        PendingKind::TriggerTarget {
            trigger,
            remaining,
            resume,
        } => {
            validate_check_resume(host, state, resume)?;
            placement::validate_target_request(host, catalog, state, pending.actor, trigger, remaining)?;
        }
        PendingKind::CleanupDiscard { count } => {
            let expected = cleanup_discard_count(host, catalog, state, pending.actor)?;
            if turn.step != Step::Cleanup
                || turn.active != pending.actor
                || *count == 0
                || *count != expected
            {
                return Err(invalid_state("Cleanup discard request changed"));
            }
        }
        PendingKind::Combat { prompt, remaining } => {
            if !execution::combat_prompt_matches(host, state, pending.actor, *prompt, remaining) {
                return Err(invalid_state("Combat request changed"));
            }
        }
        PendingKind::Priority => {}
    }
    decision_for(host, catalog, state, pending)?;
    Ok(())
}

fn validate_check_resume(host: &dyn SchedulerCoreHost, state: &State, resume: &AfterChecks) -> Result<(), Error> {
    match resume {
        AfterChecks::Priority { anchor } | AfterChecks::RetainedPriority { anchor }
            if turn(state).step != Step::Opening =>
        {
            state.player(*anchor)?;
            Ok(())
        }
        AfterChecks::ConcessionPriority { .. } | AfterChecks::ResolutionPriority { .. } =>
            super::stabilization::validate_priority_fence(host, state, resume),
        AfterChecks::Cleanup { .. } if turn(state).step == Step::Cleanup => Ok(()),
        _ => Err(invalid_state(
            "Suspended mandatory work changed its turn boundary",
        )),
    }
}

/// Validates a persisted `replacement.order` resume header across all 23
/// `ReplacementResumeKind` variants before restoring or accepting a reply.
pub fn validate_replacement_resume_target(
    state: &State,
    root_event: events::EventId,
    actor: SeatId,
    expected_actor: SeatId,
) -> Result<(), Error> {
    if actor != expected_actor || !live(state, actor) {
        return Err(invalid_state(
            "Replacement resume target changed its live responding actor",
        ));
    }
    if root_event.0 == 0 || events::event_at(state, root_event).is_none() {
        return Err(invalid_state(
            "Replacement resume target lost its committed root event",
        ));
    }
    Ok(())
}

fn validate_priority(host: &dyn SchedulerCoreHost, state: &State, actor: SeatId) -> Result<(), Error> {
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
        if host.flow_turn_directed_from(state, *seat, false).first() != Some(next) {
            return Err(invalid_state("Pass round skips a live seat"));
        }
    }
    Ok(())
}

fn validate_stack_entry(
    host: &dyn SchedulerCoreHost,
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
) -> Result<(), Error> {
    let object = &entry.object;
    if host.events_initiative_is_program(catalog, &object.program.card, object.program.ability.as_deref()) {
        host.events_initiative_validate_stack(state, catalog, entry)?;
    }
    if host.flow_miracle_is_entry(catalog, entry) {
        return host.flow_miracle_validate_stack(state, catalog, entry);
    }
    if host.flow_cascade_is_program(&object.program) {
        return host.flow_cascade_validate_stack(state, catalog, entry);
    }
    if host.events_player_speed_is_inherent_program(&object.program) {
        return host.events_player_speed_validate_stack(state, catalog, entry);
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
                np_card_program::artifacts::Operation::PhaseOutEquippedCreature,
            ]))
            && host.events_equipped_phasing_activation(state, entry).is_none()
        {
            return Err(invalid_state("saved equipped phasing lacks its activation attachment snapshot"));
        }
        let source = object
            .source
            .ok_or_else(|| invalid_state("Activated ability has no original source"))?;
        if !host.state_recognized_incarnation(state, source) {
            return Err(invalid_state(
                "Activated ability source incarnation changed",
            ));
        }
    }
    if entry.ward_payment.is_some()
        || matches!(entry.trigger_context, events::TriggerContext::Ward { .. })
    {
        placement::validate_ward_stack(host, state, catalog, entry)?;
        if entry.instruction != 0 {
            return Err(invalid_state("Stack instruction cursor is invalid"));
        }
        return Ok(());
    }
    let ability = match &object.program.ability {
        Some(id) => (if object.kind == StackKind::Spell {
            host.actions_disguise_spell_ability(id)
        } else {
            None
        })
            .or_else(|| host.effects_granted_definition(catalog, entry))
            .or_else(|| {
                if let Some(source) = physical_spell {
                    card.live_face_abilities(source)
                        .iter()
                        .find(|ability| ability.id == *id)
                        .cloned()
                } else {
                    card.all_face_abilities()
                        .find(|ability| ability.id == *id)
                        .cloned()
                }
            })
            .or_else(|| catalog.reanimation_companion(&object.program.card, id).cloned())
            .or_else(|| placement::granted_stack_program(host, catalog, state, entry))
            .or_else(|| {
                if object.kind == StackKind::ActivatedAbility {
                    host.effects_temporary_activation_definition(catalog, id)
                } else {
                    None
                }
            })
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "Ability is outside its stack card",
                )
            })?,
        None => return Err(invalid_state("Stack object has no executable ability")),
    };
    if object.kind == StackKind::ActivatedAbility
        && host.effects_temporary_activation_definition(catalog, &ability.id).is_some()
    {
        host.effects_temporary_activation_validate_activation(state, catalog, entry)?;
    }
    if object.kind == StackKind::TriggeredAbility && !entry.reflexive_body.is_empty() {
        let (r_body, r_targets, r_groups) =
            host.effects_reflexive_trigger_parts(&entry.reflexive_body);
        host.actions_validate_reflexive_stack_declaration(catalog, entry, r_targets, r_groups)?;
        let source_damage = r_body
            .map_or(false, |b| b.iter().any(np_card_program::artifacts::Operation::uses_damage_source));
        placement::validate_stack_receipt(host, catalog, state, entry, &ability)?;
        host.actions_validate_paid_action_receipts(state, catalog, entry, &ability, source_damage)?;
        let count = r_body.map_or(0, |b| b.len());
        if entry.instruction > count || (!entry.targets_checked && entry.instruction != 0) {
            return Err(invalid_state("Stack instruction cursor is invalid"));
        }
        return Ok(());
    }
    if ability.target_groups.iter().any(|group| {
        group.count == np_card_program::artifacts::action_targets::TargetCount::OpponentsAttackedThisTurn
    }) {
        let receipt = entry.trigger_occurrence.ok_or_else(|| {
            invalid_state("attack-history targets have no triggering receipt")
        })?;
        let limit = host.events_attack_target_limit(state, object.controller, receipt.cause)?;
        if object.targets.len() > usize::from(limit) {
            return Err(invalid_state("saved targets exceed distinct attacked opponents"));
        }
    }
    let _ = card;
    host.actions_validate_stack_entry_paid_cost(state, catalog, entry, &ability)?;
    placement::validate_stack_receipt(host, catalog, state, entry, &ability)?;
    let source_damage = ability
        .instructions
        .iter()
        .any(np_card_program::artifacts::Operation::uses_damage_source);
    host.actions_validate_paid_action_receipts(state, catalog, entry, &ability, source_damage)?;
    if entry.instruction > ability.instructions.len() && !entry.targets_checked {
        return Err(invalid_state("Stack instruction cursor is invalid"));
    }
    Ok(())
}

pub fn expected_source_cost(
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
pub fn has_exert_payment(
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
pub fn has_source_counter_placement(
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

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
