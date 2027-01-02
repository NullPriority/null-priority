//! Extracted verbatim from `rules-runtime/src/game/effects.rs`.
#[allow(unused_imports)]
use crate::ext_prelude::*;

pub fn resolve_next_instruction(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state("resolution target preflight is required"));
    }
    if !entry.reflexive_body.is_empty() {
        let (body, _, _) = reflexive_trigger_parts(&entry.reflexive_body);
        let Some(operation) = body.get(entry.instruction) else {
            return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
        };
        let path = InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("reflexive instruction has no stable root path"))?;
        if matches!(operation, Operation::Library {
            instruction: LibraryInstruction::ExileTopGrantPlayAndModifySourcePower,
        }) {
            if entry.instruction != 0 || body.len() != 1
                || host.scheduler_placement_granted_stack_program(catalog, state, entry).is_none()
            {
                return Err(invalid_state("Upkeep impulse lost its granted trigger receipt"));
            }
            return Ok(completed(host.zone_results_exile_top_grant_play_and_modify_source_power(
                state, catalog, entry,
            )?));
        }
        if source_sacrifice_search_payload(host, state, catalog, entry)? {
            return match operation {
                Operation::Library { instruction: LibraryInstruction::Selection {
                    selection: np_card_program::artifacts::LibrarySelection::SearchLibrary { .. },
                }} => {
                    let request = host.private_selection_privatechoice_begin(state, catalog, entry, path)?;
                    host.private_choice_expose_look(&request, state, entry)?;
                    if host.private_choice_needs_choice(&request, state, catalog, entry)? {
                        Ok(pending_effect(entry, PendingInstruction::Private { request }))
                    } else {
                        // The authored shuffle remains mandatory when a rule
                        // prohibits the search itself.
                        host.private_choice_commit_prohibited_shuffle(&request, state, catalog, entry)
                    }
                }
                Operation::GainLife { amount } => {
                    let source = host.bindings_source_facts(state, catalog, entry)?;
                    host.events_apply_life_batch(state, catalog, LifeBatch {
                        losses: Vec::new(),
                        gain: LifeGainPlan::Fixed { seat: entry.object.controller, amount: *amount },
                        source,
                        cause: cause(entry),
                    }).map_err(|error| effect_error(entry, error))?;
                    Ok(completed(true))
                }
                _ => Err(invalid_state("land-search reflexive trigger changed its instruction")),
            };
        }
        return execute_instruction(host, state, catalog, entry, operation, &path);
    }
    if let Some(splice) = splice_step_frame(host, catalog, entry)? {
        return match splice {
            SpliceStep::Exhausted => Ok(EffectProgress::Complete(InstructionOutcome::Exhausted)),
            SpliceStep::Frame(scoped) => {
                let Some(current) = current_instruction(host, catalog, &scoped)? else {
                    return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
                };
                let progress = if catalog.schema_version() >= 4 {
                    execute_v4_path(host, state, catalog, &scoped, current.path)?
                } else {
                    execute_instruction(host, state, catalog, &scoped, current.operation, &current.path)?
                };
                Ok(rebind_pending_frame(progress, entry))
            }
        };
    }
    let Some(current) = current_instruction(host, catalog, entry)? else {
        return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
    };
    if let Some(scoped) = host.modal_occurrence_frame(catalog, entry)? {
        if !host.modal_occurrence_legal(catalog, state, &scoped)? {
            return Ok(completed(false));
        }
        let progress = execute_v4_path(host, state, catalog, &scoped, current.path)?;
        return Ok(rebind_pending_frame(progress, entry));
    }
    if catalog.schema_version() >= 4 {
        return execute_v4_path(host, state, catalog, entry, current.path);
    }
    execute_instruction(host, state, catalog, entry, current.operation, &current.path)
}

// The original scalar execution function stays the one mutation dispatcher.
// These V4 wrappers only choose and advance an immutable child.
pub fn execute_v4_path(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    mut current: InstructionPath,
) -> Result<EffectProgress, Error> {
    loop {
        host.designations_reconcile_static_ascend(catalog, state)?;
        let operation = host.path_operation_at(catalog, entry, &current)?;
        let progress = match operation {
            Operation::Sequence { .. } | Operation::Conditional { .. } => {
                if let Some(child) =
                    host.path_select_branch(state, catalog, entry, operation, &current)?
                {
                    current = child;
                    continue;
                }
                completed(false)
            }
            Operation::Library { instruction: LibraryInstruction::LookCreatureToHandOrDraw }
                if state.top_of_library(entry.object.controller).is_none() =>
                host.library_finish_creature_window(state,catalog,entry,0,0,false)?,
            Operation::Library {
                instruction:
                    LibraryInstruction::LookCreatureToHandOrDraw | LibraryInstruction::Selection { .. }
                    | LibraryInstruction::VariableSelection { .. }
                    | LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. },
            }
            | Operation::SelectFromHand { .. } => {
                let redraw = match operation {
                    Operation::SelectFromHand { instruction: np_card_program::artifacts::HandSelection::BottomThenDraw {
                        event_player, draw_offset, ..
                    }} => {
                        let Some(player) = host.private_selection_hand_redraw_player(state, entry, *event_player)? else {
                            return Ok(completed(false));
                        };
                        Some((player, u32::from(*draw_offset)))
                    }
                    _ => None,
                };
                let request = host.private_selection_privatechoice_begin(
                    state,
                    catalog,
                    entry,
                    current.clone(),
                )?;
                host.private_choice_expose_look(&request, state, entry)?;
                if host.private_choice_needs_choice(&request, state, catalog, entry)? {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::Private { request },
                    ));
                }
                if host.private_choice_requires_prohibited_shuffle(&request) {
                    return host.private_choice_commit_prohibited_shuffle(&request, state, catalog, entry);
                }
                if host.private_choice_has_nonempty_variable_window(&request) {
                    return host.private_choice_commit_empty_remainder(&request, state, catalog, entry);
                }
                if matches!(operation, Operation::SelectFromHand {
                    instruction:np_card_program::artifacts::HandSelection::ShuffleSelectedThenDraw,
                }) {
                    host.events_shuffle_library_for_effect(state,entry.object.controller,cause(entry))
                        .map_err(|error| effect_error(entry,error))?;
                    return Ok(completed(true));
                }
                if let Some((player, draws)) = redraw {
                    return host.draws_start(state, catalog, entry, player, draws);
                }
                completed(false)
            }
            Operation::Library { instruction: LibraryInstruction::RevealDefendingTopLandToHand } => {
                if let Some(revealed) = host.target_reveal_begin_defending_reveal(state, catalog, entry)? {
                    host.target_reveal_prepare_revealed_entry(state, catalog, entry, revealed)?
                } else {
                    completed(false)
                }
            }
            Operation::Library { instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom } =>
                host.target_reveal_reveal_creature_otherwise_may_bottom(state, catalog, entry, current.clone())?,
            Operation::Library { instruction: LibraryInstruction::RevealLandTappedOtherwiseDraw } =>
                host.target_reveal_reveal_land_tapped_or_draw(state, catalog, entry)?,
            Operation::Library {
                instruction: instruction @ (LibraryInstruction::RevealLandOrHand
                    | LibraryInstruction::RevealCreatureOrGraveyard
                    | LibraryInstruction::RevealTopToHandLoseManaValue
                    | LibraryInstruction::RevealTopToHandLife { .. }),
            } => {
                if let Some(revealed) =
                    host.target_reveal_begin_controller_reveal(state, catalog, entry, instruction)?
                {
                    host.target_reveal_prepare_revealed_entry(state, catalog, entry, revealed)?
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::ShuffleTargetPlayer,
            } => {
                if let Some(owner) = host.batch_bound_player(
                    state, catalog, entry, &RecipientRef::AnnouncedTarget { slot: 0 },
                )? {
                    host.events_shuffle_library_for_effect(state, owner, cause(entry))
                        .map_err(|error| effect_error(entry, error))?;
                    completed(true)
                } else {
                    completed(false)
                }
            }
            Operation::Library { instruction: LibraryInstruction::PlayOpponentsTopWhileExiled } => {
                completed(host.zone_results_exile_opponents_top_while_exiled(state, catalog, entry)?)
            }
            Operation::Library { instruction: LibraryInstruction::PlayAttackerTopWhileExiled } => {
                let actor = entry.object.controller;
                let cause = entry.trigger_occurrence.and_then(|receipt| receipt.discovery)
                    .ok_or_else(|| invalid_state("attacker exile lacks discovery"))?;
                let owner = host.events_occurrences_attacking_opponent_for_exile(state, actor, cause)
                    .ok_or_else(|| invalid_state("attacker exile lost its attack declaration"))?;
                if state.player(owner)?.in_game {
                    completed(host.zone_results_exile_attacking_opponent_top(state, catalog, entry, owner)?)
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::PlayOpponentTopThreeNextOwnTurn,
            } => {
                if let Some(owner) = host.batch_bound_player(
                    state, catalog, entry, &RecipientRef::AnnouncedTarget { slot: 0 },
                )? {
                    completed(host.zone_results_exile_opponent_prefix_through_next_own_turn(state, catalog, entry, owner)?)
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::PlayOpponentTopThisTurn,
            } => {
                if let Some(owner) = host.batch_bound_player(
                    state, catalog, entry, &RecipientRef::AnnouncedTarget { slot: 0 },
                )? {
                    completed(host.zone_results_exile_opponent_top_for_turn(state, catalog, entry, owner)?)
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::Shuffle,
            } => {
                host.events_shuffle_library_for_effect(state, entry.object.controller, cause(entry))
                    .map_err(|error| effect_error(entry, error))?;
                completed(true)
            }
            Operation::Library {
                instruction: LibraryInstruction::ExileTopForCombatImpulse { mode },
            } => completed(host.zone_results_exile_top_for_combat_impulse(state, catalog, entry, *mode)?),
            Operation::Library { instruction: LibraryInstruction::ExileTopForFreePlay } =>
                completed(host.zone_results_exile_controller_top_for_free_play(state, catalog, entry)?),
            Operation::Library {
                instruction: LibraryInstruction::ExileAmountAndPermit { amount },
            } => {
                let count = host.amounts_magnitude(state, catalog, entry, amount)?;
                if count > 0 {
                    host.zone_results_exile_top_and_permit(
                        state,
                        catalog,
                        entry,
                        usize::try_from(count).map_err(|_| invalid_state("impulse count overflow"))?,
                        false,
                        np_card_program::artifacts::library::ImpulseDuration::UntilEndOfNextTurn,
                    )?;
                }
                completed(count > 0)
            }
            Operation::Library {
                instruction:
                    LibraryInstruction::ExileTopAndPermit {
                        count,
                        graveyard_free,
                        duration,
                    },
            } => {
                host.zone_results_exile_top_and_permit(
                    state,
                    catalog,
                    entry,
                    usize::from(*count),
                    *graveyard_free,
                    *duration,
                )?;
                completed(true)
            }
            Operation::Explore if catalog.schema_version() >= 6 => {
                let instruction = LibraryInstruction::Explore { target: None };
                match host.library_begin(state, catalog, entry, current.clone(), instruction)? {
                    LibraryProgress::Complete => completed(true),
                    LibraryProgress::Pending(request) => {
                        return Ok(pending_effect(entry, PendingInstruction::Library { request }));
                    }
                }
            }
            Operation::Library { instruction: LibraryInstruction::RevealThroughLand { damaged_player } } => {
                host.reveal_until_resolve_prefix(state,catalog,entry,&current,*damaged_player,true)?
            }
            Operation::Library { instruction: LibraryInstruction::Parley { reward } } =>
                host.parley_resolve(state, catalog, entry, reward)?,
            Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition } } =>
                host.search_partition_begin(state, catalog, entry, current.clone(), *partition)?,
            Operation::Library { instruction: LibraryInstruction::Clash { .. } } =>
                host.clash_begin(state, entry, current.clone()),
            Operation::Library { instruction: LibraryInstruction::RevealTopDrawIfCreature } =>
                host.library_reveal_top_draw_if_creature(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::LookAtEachLibraryTop } =>
                host.library_look_at_each_library_top(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::EachPlayerRevealTopLoseManaValueToHand } =>
                host.library_reveal_each_top_lose_mana_value_to_hand(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals } =>
                host.library_mill_enchanted_player_by_graveyard_arrivals(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::ExileTopGrantPlayAndModifySourcePower } =>
                completed(host.zone_results_exile_top_grant_play_and_modify_source_power(state, catalog, entry)?),
            Operation::Library { instruction } => {
                match host.library_begin(state, catalog, entry, current.clone(), instruction.clone())? {
                    LibraryProgress::Complete => completed(true),
                    LibraryProgress::Pending(request) => {
                        return Ok(pending_effect(
                            entry,
                            PendingInstruction::Library { request },
                        ));
                    }
                }
            }
            _ => execute_instruction(host, state, catalog, entry, operation, &current)?,
        };
        if state.result().is_some() {
            return Ok(progress);
        }
        match progress {
            EffectProgress::Pending(mut decision) => {
                if decision.continuation.pending.owned_path(host).is_none()
                    && decision.continuation.instruction_path.is_none()
                {
                    decision.continuation.instruction_path = Some(current);
                }
                return Ok(EffectProgress::Pending(decision));
            }
            progress @ EffectProgress::CompleteWithReceipt { .. } => {
                if !current.children().is_empty() {
                    return Err(invalid_state(
                        "receipted result requires its exact top-level adjacency",
                    ));
                }
                return Ok(progress);
            }
            EffectProgress::Complete(outcome) => {
                if let Some(next) = host.path_after_child_commit(catalog, entry, &current)? {
                    current = next;
                } else {
                    return Ok(EffectProgress::Complete(outcome));
                }
            }
        }
    }
}

pub fn enqueue_reflexive_operation(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<bool, Error> {
    enqueue_reflexive_after(host, state, catalog, entry, operation, cause(entry))
}

pub fn enqueue_reflexive_after(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    committed_cause: Option<EventId>,
) -> Result<bool, Error> {
    let Operation::ReflexiveTrigger {
        controller,
        target_schema_present: _,
        targets,
        target_groups,
        body,
        paid_x_binding,
        mechanic_ids: _,
    } = operation
    else {
        return Err(invalid_artifact(
            "expected a reflexive_trigger operation",
        ));
    };
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "reflexive_trigger requires artifact schema 6",
        ));
    }
    if body.is_empty() {
        return Err(invalid_artifact(
            "reflexive_trigger body must be non-empty",
        ));
    }
    let seats = host.bindings_bound_player_set(state, entry, controller)?;
    let seat = match seats.as_slice() {
        [] => return Ok(false),
        [seat] => *seat,
        _ => {
            return Err(invalid_state(
                "reflexive_trigger requires a single live controller seat",
            ));
        }
    };
    let Some(ability) = entry.object.program.ability.clone() else {
        return Err(invalid_state(
            "reflexive_trigger requires an originating ability id",
        ));
    };
    let Some(event_cause) = committed_cause.filter(|id| id.0 > 0) else {
        return Err(invalid_state(
            "reflexive_trigger requires a committed causal event id",
        ));
    };
    let reflexive_paid_x = if *paid_x_binding {
        entry
            .paid_cost
            .as_ref()
            .and_then(|receipt| receipt.declaration.announced_x)
            .or(entry.reflexive_paid_x)
    } else {
        None
    };
    let spec = np_rules_state_data::events::triggers::TriggerSpec {
        source: entry.object.source,
        controller: seat,
        card: entry.object.program.card.clone(),
        ability,
    };
    // TriggerState::validate requires `discovery.is_some()` whenever
    // `context` is non-None, and `enqueue_reflexive` stores `discovery: None`,
    // so pass `TriggerContext::None` to preserve state invariants.
    let payload = if !targets.is_empty() || !target_groups.is_empty() {
        vec![operation.clone()]
    } else {
        body.clone()
    };
    host.events_enqueue_reflexive_trigger(
        state,
        spec,
        event_cause,
        np_rules_state_data::events::occurrences::TriggerContext::None,
        payload,
        reflexive_paid_x,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

