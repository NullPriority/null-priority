//! Extracted verbatim from `rules-runtime/src/game/effects.rs`.
#[allow(unused_imports)]
use crate::ext_prelude::*;

pub fn execute_instruction(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    // CR 608.2b keeps a multi-target spell on the stack if any target is
    // legal. An exchange still needs both endpoints (CR 701.10a). A
    // targeted destruction cannot use a protected or transferred object.
    if entry.instruction == 0 && path.children().is_empty()
        && entry.reflexive_body.is_empty() && entry.object.targets.len() > 1
    {
        use np_card_program::artifacts::instruction::ExchangePermanentRef;
        let legal = |slot: u8| -> Result<bool, Error> {
            Ok(host.bindings_legal_target_object(state, catalog, entry, usize::from(slot))?.is_some())
        };
        match operation {
            Operation::ExchangePermanentControl { left, right } => {
                for endpoint in [left, right] {
                    if let ExchangePermanentRef::Target { slot } = endpoint && !legal(*slot)? {
                        return Ok(completed(false));
                    }
                }
            }
            Operation::DestructionBatch { batch } => {
                if let np_card_program::artifacts::RecipientRef::AnnouncedTarget { slot } = &batch.recipients
                    && !legal(*slot)?
                {
                    return Ok(completed(false));
                }
            }
            Operation::Destroy { target } if !legal(*target)? => return Ok(completed(false)),
            _ => {}
        }
    }
    if entry.reflexive_body.is_empty() && path.children().is_empty()
        && matches!(operation, Operation::ReturnToHand { target: 1 } | Operation::UntapTarget { target: 1 })
        && let Some(scope) = current_instruction(host, catalog, entry)?
        && np_card_program::artifacts::target_plan::counter_then_permanent_clause(scope.body)
        && host.bindings_legal_bound_object(state, catalog, entry, 1)?.is_none()
    {
        return Ok(completed(false));
    }
    if let Operation::ReturnToHand { target } | Operation::Destroy { target } = operation
        && let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        && let Some(body) = np_card_program::artifacts::target_plan::battlefield_then_own_graveyard_return(
            &ability.target_groups,
        ).or_else(|| np_card_program::artifacts::target_plan::creature_destroy_then_optional_return(
            &ability.target_groups,
        ))
        && ability.instructions.as_slice() == body.as_slice()
        && (usize::from(*target) >= entry.object.targets.len()
            || host.bindings_legal_bound_object(state, catalog, entry, usize::from(*target))?.is_none())
    {
        return Ok(completed(false));
    }
    if entry.instruction == 1
        && matches!(operation, Operation::Destroy { .. } | Operation::Reanimate { .. } | Operation::AddCounters { .. })
        && let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        && let Some(body) = np_card_program::artifacts::target_plan::opposing_return_body(
            &ability.target_groups,
        )
        && ability.instructions.as_slice() == body.as_slice()
        && let Some(slot) = operation.target_slot()
        && host.bindings_legal_target_object(state, catalog, entry, slot)?.is_none()
    {
        return Ok(completed(false));
    }
    if let Some(slot) = operation.target_slot()
        && let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        && matches!(ability.kind, AbilityKind::AwakenedSpell { .. })
    {
        let requirement = ability.targets.get(slot)
            .ok_or_else(|| invalid_state("Awaken instruction lost its exact target clause"))?;
        let Some(target) = host.bindings_current_bound_target(state, entry, slot)? else {
            return Ok(completed(false));
        };
        if !host.actions_target_is_legal(state, catalog, host.bindings_target_context(entry), requirement, &target)? {
            return Ok(completed(false));
        }
    }
    if entry.reflexive_body.is_empty()
        && let Some(ability) = resolution_ability(host, catalog, entry)?
        && (np_card_program::artifacts::target_plan::damage_then_tap_next_untap(&ability.instructions)
            || np_card_program::artifacts::target_plan::independent_combat_prevention(&ability.instructions))
        && let Some(slot) = operation.target_slot()
        && host.bindings_legal_target_object(state, catalog, entry, slot)?.is_none()
    {
        return Ok(completed(false));
    }
    if matches!(operation, Operation::Destroy { target: 0 })
        && let Some(ability) = resolution_ability(host, catalog, entry)?
        && np_card_program::artifacts::target_plan::admits_optional_destroy_player_mill(
            ability, &ability.targets, &ability.target_groups)
        && (host.bindings_bound_target_group(entry, 0)?.is_empty()
            || host.bindings_legal_target_object(state, catalog, entry, 0)?.is_none())
    {
        return Ok(completed(false));
    }
    if entry.object.targets.is_empty()
        && let Some(ability) = resolution_ability(host, catalog, entry)?
        && np_card_program::artifacts::target_plan::admits_optional_exile_power_life(
            ability, &ability.targets, &ability.target_groups)
        && ability.instructions.contains(operation)
        && host.bindings_bound_target_group(entry, 0)?.is_empty()
    {
        return Ok(completed(false));
    }
    let paid_reflexive_damage = matches!(operation, Operation::DamageAmount {
        amount: np_card_program::artifacts::quantity::AmountExpr::Captured(
            np_card_program::artifacts::quantity::BoundAmountRef::ReflexiveSacrificedCreaturePower { .. },
        ), ..
    });
    if (entry.reflexive_body.is_empty() || paid_reflexive_damage)
        && let Some(progress) = host.normalized_execute(state, catalog, entry, path)?
    {
        return Ok(progress);
    }
    if matches!(operation, Operation::PlaceSourceDepartureCounters { death_only: true, .. }
        | Operation::ReanimateTargetToOwner { .. })
        && single_declared_target_group_len(host, entry)? == Some(0)
    {
        return Ok(completed(false));
    }
    if matches!(operation, Operation::RemoveAllTargetCounters { target: 0, counter: None })
        && let Some(declared) = single_declared_target_group_len(host, entry)?
        && (declared == 0 || host.bindings_legal_target_object(state, catalog, entry, 0)?.is_none())
    {
        return Ok(completed(false));
    }
    if let Operation::CreateAttachedRoleToken { token, target: 0 } = operation
        && resolution_ability(host, catalog, entry)?.is_some_and(AbilityDefinition::has_optional_wicked_role_host)
    {
        return Ok(completed(host.tokens_create_grouped_role(state, catalog, entry, token, 0)?));
    }
    // The tax spell's second clause can have no announced occurrence. Read
    // the committed group before the ordinary mandatory-target binder.
    if matches!(operation, Operation::CounterUnlessPaidAmount { target: 1, result: None, .. })
        && resolution_ability(host, catalog, entry)?.is_some_and(|ability|
            host.conditional_counter_is_post_counter_power_tax(ability, &ability.target_groups))
        && host.bindings_bound_target_group(entry, 1)?.is_empty()
    {
        return Ok(completed(false));
    }
    let target = if let Some(slot) = operation.target_slot().filter(|_| {
        operation.target_controller_slot().is_none()
            // Manifest reads the live controller or the committed departure of its announced creature.
            && !matches!(operation, Operation::ManifestForTargetController { .. })
            // The counter has removed the spell by the time this choice starts.
            // The optional actor binds to its committed counter-target snapshot.
            && !matches!(operation, Operation::OptionalControlled { optional }
                if optional.is_counter_controller_draw())
            && !matches!(operation, Operation::CreateToken {
                recipient: Some(RecipientRef::TargetOwner { .. }), ..
            })
            && !matches!(
                operation,
                Operation::RevealLibraryTopFor { .. }
                    | Operation::ExtraTurn { .. }
                    | Operation::ExtraTurnIfOpponentCastColor { .. }
                    | Operation::ScheduleTurnSkip { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ReturnToHandTargets { .. }
                    | Operation::ExileTargets { .. }
                    | Operation::ExileSourceWithAttacker
                    | Operation::AcquireMonarch { .. }
                    | Operation::PlacePlayerCounters { .. }
                    | Operation::PlacePlayerCountersAmount { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::TapTargetPlayerLandsAndEmptyMana { .. }
                    | Operation::TapPublicSetAndProhibitUntap { .. }
                    | Operation::ScheduleExtraCombat { .. }
                    | Operation::MoveToOwnerLibrary { .. }
                    | Operation::PutGraveyardTargetsInLibrary { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::DiscardHandsThenDraw { .. }
                    | Operation::DiscardDrawUpTo { .. }
                    | Operation::InspectHandAndAct { .. }
                    | Operation::InspectTargetLibrary { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::GainControlSet { .. }
                    | Operation::ExchangePermanentControl { .. }
                    | Operation::GiveControl { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::ChooseGraveyardCardToZone { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::CreateDamageRedirection { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::CreateAttachedRoleToken { target: 1, .. }
                    | Operation::CommittedSacrifice { .. }
                    | Operation::PhaseOutPermanent { .. }
                    | Operation::CopyStackItem { .. }
                    | Operation::Goad { .. }
                    | Operation::GoadCreatures { .. }
                    | Operation::Detain { .. }
                    | Operation::Suspect { .. }
                    | Operation::ManifestTopWithCounters { .. }
                    | Operation::ManifestDreadAttachSource
                    | Operation::ManifestTop
                    | Operation::ManifestTopTwo | Operation::ManifestHand
                    | Operation::CloakTop | Operation::CloakTopFiveChooseTwo
                    | Operation::ManifestDread
                    | Operation::ManifestDreadWithCounters { .. }
                    | Operation::ManifestTopAttachSourceAsAura
                    | Operation::KinshipReveal { .. }
                    | Operation::BoundedHandCast { .. }
                    | Operation::Discover { .. }
                    | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
                    | Operation::ReturnOwnCommanderToHand
                    | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
                    | Operation::Connive { .. }
                    | Operation::OfferModularCounterTransfer { .. }
                    | Operation::OfferGraftCounterMovement
                    | Operation::ChooseMyriadTokenDestinations { .. }
                    | Operation::EncoreTokens
                    | Operation::Extort { .. }
                    | Operation::RecycleGraveyardsIntoLibraries { .. }
                    | Operation::ReturnRandomGraveyardCards { .. }
                    | Operation::PrepareSource { .. }
                    | Operation::PrepareTarget { .. }
                    | Operation::BecomeSaddled
                    | Operation::GainClassLevel { .. }
                    | Operation::ChooseCreatureType { .. }
                    | Operation::ChooseBasicLandType { .. }
                    | Operation::AddCountersToAttached { .. }
                    | Operation::AddCountersToTargets { .. }
                    | Operation::CounterContextStack { .. }
                    | Operation::SuspectSourceAttachment
                    | Operation::SuspectSource
                    | Operation::ClearSuspected { .. }
                    | Operation::Endure { .. }
                    | Operation::ReanimateContextCardLki { .. }
                    | Operation::ReturnContextCardLkiToOwnerHand { .. }
                    | Operation::ReanimateAttachmentDeparture { .. }
                    | Operation::ModifyTargets { .. }
                    | Operation::ModifyTargetDynamic { up_to: Some(_), .. }
                    | Operation::ModifyTargetCharacteristics { until_controller_next_turn: true, .. }
                    | Operation::ChooseAttackingTokenDestinations { .. }
                    | Operation::DestroyAllWithFollowup { .. }
                    | Operation::AttachTargetEquipment { .. }
                    | Operation::AttachTargetAuraOrEquipment
                    | Operation::AttachSourceAura
                    | Operation::TapTargetForManaValue
                    | Operation::AttachTargetToEntry { .. }
                    | Operation::AttachSourceToEntry
                    | Operation::AttachEntryToTarget { .. }
                    | Operation::CreateEmblem(..)
                    | Operation::DamageWithDeathExile { .. }
                    | Operation::CreaturePowerDamageBy { .. }
                    | Operation::ChooseDamageSource { .. }
                    | Operation::RemoveCounters { .. }
                    | Operation::DoubleCountersOnTargets { .. }
                    | Operation::DestroyTargets { .. }
                    | Operation::DestroyCreatureIf { .. }
                    | Operation::MoveCounters { .. }
                    | Operation::CopyUntilEndOfTurn { .. }
                    | Operation::GrantNextSpellCostReduction { .. }
                    | Operation::SwitchPowerToughness { .. }
                    | Operation::RequireBlockingThisCombat { .. }
                    | Operation::RemoveFromCombat { .. }
                    | Operation::ReflexiveTrigger { .. }
                    | Operation::WinGame { .. }
                    | Operation::SetLifeTotal { .. }
                    | Operation::ExchangeLifeTotals { .. }
                    | Operation::ExchangeLifeAndSourceCharacteristic { .. }
            )
    }) {
        let Some(target) = host.bindings_current_bound_target(state, entry, slot)? else {
            return Ok(completed(false));
        };
        Some(target)
    } else {
        None
    };
    match operation {
        Operation::ControllerHexproofUntilEndOfTurn => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("turn player hexproof requires artifact schema 6"));
            }
            let player = StateMoreExt::player_mut(state, entry.object.controller)
                .map_err(|error| effect_error(entry, error))?;
            if !player.in_game {
                return Ok(completed(false));
            }
            player.hexproof_until_end_of_turn = true;
            return Ok(completed(true));
        }
        Operation::AdditionalLandPlay | Operation::AdditionalLandPlays { .. } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "additional land play requires artifact schema 6",
                ));
            }
            let actor = entry.object.controller;
            let current = host.scheduler_turn(state);
            if current.active != actor || !state.player(actor).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let turn = current.number;
            let count = match operation {
                Operation::AdditionalLandPlays { count } => *count,
                _ => 1,
            };
            // Each native receipt authorizes one additional play and is consumed once.
            for _ in 0..count {
                let kind = EventKind::AdditionalLandPlayGranted { seat:actor, turn };
                let grant = match cause(entry) {
                    Some(parent) => host.events_emit_caused(state, parent, kind),
                    None => host.events_emit(state, kind),
                }.map_err(|error| effect_error(entry,error))?;
                host.state_grant_additional_land_play(state, actor, grant)
                    .map_err(|error| effect_error(entry,error))?;
            }
            return Ok(completed(true));
        }
        Operation::SuppressOccurrenceCombatDamage => {
            let attacker = if let np_rules_state_data::events::occurrences::TriggerContext::Attack { attacker, .. } = entry.trigger_context
                && let Some(receipt) = entry.trigger_occurrence
                && matches!(host.events_event_at(state, receipt.cause).map(|row| &row.kind),
                    Some(EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersUnblocked { .. })))
            {
                if entry.object.source != Some(attacker) {
                    return Err(invalid_state("unblocked suppression changed its source attacker"));
                }
                host.events_attack_recipient_for_trigger(state, &entry.trigger_context)
                    .map_err(|error| effect_error(entry, error))?;
                attacker
            } else {
                host.bindings_blocked_attacker(state, entry)?
            };
            let cause = cause(entry).ok_or_else(|| invalid_state("combat suppression lacks its cause"))?;
            let changed = host.combat_suppress_combat_damage(state, attacker, cause)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::DestroySource |
        Operation::DestroyBlockingPair |
        Operation::DamageFromBlockedAttacker { .. }
        | Operation::GoadedAttackerDamagesItsController
        | Operation::DamageAttackedPlayerOrPlaneswalker
        | Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker |
        Operation::AllocatedDamage { .. }
        | Operation::DamageFromOccurrence { .. }
        | Operation::DamageOpponentsByArrivalCount
        | Operation::RepeatCombatDamageToOtherOpponents | Operation::AttackerDamageEachOpponent { .. }
        | Operation::TappedCreatureDamageEachOpponent { .. }
            | Operation::DamageBlockCounterpart { .. }
        | Operation::DamageEntryObject { .. }
        | Operation::DamageEntrantWithDinosaurPower
        | Operation::DamageCombatParticipant { .. }
        | Operation::DamageSourceAttachment { .. }
        | Operation::DamageSourceAttachmentController { .. }
        | Operation::DamageToCommittedTarget { .. }
        | Operation::DamageToDamagedCreatureController { .. }
        | Operation::DamageEachPlayerHalfLife
        | Operation::TargetedDamageWithExcessPowerAndTrample { .. }
        | Operation::DamageByPlayerCount { .. }
        | Operation::UnpreventableDamage { .. }
        | Operation::Damage { .. }
        | Operation::DamageTo { .. }
        | Operation::DamageToAmount { .. }
        | Operation::DamageAmount { .. }
        | Operation::DrawIfAnotherCreatureDiedAttacking { .. }
        | Operation::TargetedDamageWithLifeGain { .. }
        | Operation::TargetedDamageWithExcessLifeGain { .. }
        | Operation::DamagePlayerAndCreatures { .. }
        | Operation::TargetedDamageWithExcessTreasure { .. }
        | Operation::DamageBatch { .. }
        | Operation::DamageBatchWithFollowup { .. }
        | Operation::AnnouncedXCreatureCohortDamage { .. }
        | Operation::CreaturePowerDamage { .. }
        | Operation::GainLife { .. }
        | Operation::GainLifeAmount { .. }
        | Operation::LoseLifeByPlayerCount { .. }
        | Operation::LifeBatch { .. }
        | Operation::Destroy { .. }
        | Operation::DestructionBatch { .. }
        | Operation::DamageNonbasicDestroyTargetController { .. } => {
            return Err(invalid_state(
                "normalizable instruction has no validated canonical operand",
            ));
        }
        Operation::GainLifeForSliverDamageDealer => {
            let np_rules_state_data::events::occurrences::TriggerContext::Damage { event } = entry.trigger_context else {
                return Err(invalid_state("Sliver life gain is missing its damage occurrence"));
            };
            if entry.object.kind != StackKind::TriggeredAbility
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("Sliver life gain changed its damage receipt"));
            }
            let Some(EventKind::Damage { source, dealt: amount @ 1.., .. }) =
                host.events_event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("Sliver life gain has no committed dealt damage")); };
            let seat = source.object.and_then(|object| state.object(object).ok().map(|card| card.controller)
                .or_else(|| host.events_departure(state, object).map(|receipt| receipt.before.controller)))
                .unwrap_or(source.controller);
            if !state.player(seat).is_ok_and(|player| player.in_game) {
                return Ok(completed(false));
            }
            let observer = host.bindings_source_facts(state, catalog, entry)?;
            host.events_apply_life_batch(state, catalog, LifeBatch {
                losses: Vec::new(), gain: LifeGainPlan::Fixed { seat, amount: *amount },
                source: observer, cause: Some(event),
            }).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::DrawFromResult { result } => {
            return host.result_draws_execute(state, catalog, entry, *result);
        }
        Operation::OfferSeatDraw { offer } => {
            return host.seat_draw_offer_advance(state, catalog, entry, offer);
        }
        Operation::DrawByPublicCount { quantity } => {
            return host.draws_public_count_execute(state, catalog, entry, *quantity);
        }
        Operation::DrawRevealDiscardNonland => {
            return host.draws_start(state, catalog, entry, entry.object.controller, 1);
        }
        Operation::GainLifeFromDestroyTargetSubtype { subtype } => {
            return host.zone_results_life_from_destroy_target_subtype(state, catalog, entry, subtype);
        }
        Operation::Draw { .. } | Operation::DrawFor { .. } | Operation::DrawForAmount { .. }
        | Operation::DrawForAttackAvoidingController => {
            return Err(invalid_state(
                "draw instruction lost its canonical recipient",
            ));
        }
        Operation::ReturnToHand { .. }
        | Operation::ReturnElfCardAndGainPowerLife { .. }
        | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. }
        | Operation::PutExiledCardInOwnerGraveyard { .. }
        | Operation::ReturnAnnouncedGraveyardTargetsToHand
        | Operation::MoveAnnouncedTargets { .. }
        | Operation::ReturnToHandTargets { .. }
        | Operation::Exile { .. }
        | Operation::ExileOwnGraveyardPermanentForPlay
        | Operation::ExileTargets { .. }
        | Operation::ExileSameGraveyardThenDrain
        | Operation::ExileGraveyardGroupWithLife { .. }
        | Operation::ExileGraveyardGroupForClue { .. }
        | Operation::ExileGraveyardGroupForCopies { .. }
        | Operation::ExileSourceWithAttacker
        | Operation::ExileBelowRevealedManaValue
        | Operation::ExileTargetUpToRevealedPower
        | Operation::AirbendTargets { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::Reanimate { .. }
        | Operation::ReanimateWithSubtypeEntryCounter { .. }
        | Operation::ReanimateThenGainToughness
        | Operation::ReanimateTargets { .. }
        | Operation::ReanimateTargetToOwner { .. }
        | Operation::ReanimateOwnCreatureWithRider { .. }
        | Operation::ReanimateWithForm { .. }
        | Operation::ReanimateObservedDeathWithForm { .. }
        | Operation::ReanimateOpposingGraveyardCohort
        | Operation::ReanimateSmallGraveyardCreaturesThenCounter
        | Operation::ReturnLinkedExiled { .. }
        | Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
        | Operation::ReturnDelayedLinkedCohort { .. }
        | Operation::ReturnLinkedWithFirstStrike
        | Operation::ReturnLinkedWithSubtypeDraw { .. }
        | Operation::SacrificeAllBattlefieldCreatures
        | Operation::SacrificeOtherBattlefieldCreatures
        | Operation::ReturnGraveyardCreaturesExceptSacrificed
        | Operation::MovePublicZoneSet { .. }
        | Operation::MovePublicZoneSetWithFollowup { .. } => {
            return start_zone_change(host, state, catalog, entry, operation, target, path);
        }
        Operation::SacrificeSourceAtAttackerCounterThreshold { .. } => {
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::SacrificeSourceByCurrentController => {
            if host.bindings_live_battlefield_source(state, entry).is_none() {
                return Ok(completed(false));
            }
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::SacrificeSource | Operation::SacrificeSourceUnlessCastWith { .. }
        | Operation::SacrificeSourceUnlessEscaped
        | Operation::SacrificeSourceForLandSearch { .. }
        | Operation::SacrificeSourceForTokens { .. } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            if state
                .object(source)
                .map_err(|error| effect_error(entry, error))?
                .controller
                != entry.object.controller
            {
                return Ok(completed(false));
            }
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::ReturnSourceToHand => {
            let source_obj = entry.object.source;
            let live_bf = host.bindings_live_battlefield_source(state, entry).is_some();
            let own_gy = source_obj
                .and_then(|object| state.object(object).ok())
                .is_some_and(|card| {
                    card.zone == Zone::Graveyard && card.owner == entry.object.controller
                });
            if !live_bf && !own_gy {
                return Ok(completed(false));
            }
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::ReturnGraveyardAuraAttached { .. } => {
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::ReturnCounterlessDeathTapped | Operation::ReturnDeathArrivalTappedToOwner
        | Operation::ReanimateDeathArrivalAndAttachEquipment
        | Operation::ReturnControlledDeathWithFlyingCounter => {
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::ReanimateSourceWithCounter { .. }
        | Operation::UnearthSource => {
            if !entry
                .object
                .source
                .and_then(|object| state.object(object).ok())
                .is_some_and(|card| {
                    card.zone == Zone::Graveyard && card.owner == entry.object.controller
                })
            {
                return Ok(completed(false));
            }
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::RevealLibraryTopFor { .. } => {
            let prior = entry.previous_effect_result.as_ref().ok_or_else(|| {
                invalid_state("library reveal has no authenticated earlier shuffle")
            })?;
            let Some(revealed) =
                host.target_reveal_begin_top_reveal(state, catalog, entry, path, prior)?
            else {
                return Ok(completed(false));
            };
            return host.target_reveal_prepare_revealed_entry(state, catalog, entry, revealed);
        }
        Operation::TapAnnouncedPermanentsOfTargetPlayer => {
            return Ok(completed(host.turn_result_tap_target_player_announced_permanents(state, catalog, entry)?));
        }
        Operation::SkipNextTurn { .. } | Operation::ScheduleTurnSkip { .. } => {
            return Ok(completed(host.scheduler_schedule_turn_skip(
                catalog, state, entry, path,
            )?));
        }
        Operation::ExtraTurn { .. } | Operation::ExtraTurnIfOpponentCastColor { .. }
        | Operation::ExtraTurnWithEndStepLoss { .. } => {
            return Ok(completed(host.scheduler_schedule_extra_turn(
                catalog, state, entry, path,
            )?));
        }
        Operation::GrantDeclarationRestriction {
            restriction: np_card_program::combat_spec::DeclarationRestriction::SourceBlockPair { required },
            ..
        } => {
            let Some(attacker) = entry.object.source else {
                return Ok(completed(false));
            };
            host.layers_add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                object_operand(target)?,
                np_card_program::combat_spec::DeclarationRestriction::BoundBlockPair {
                    attacker, required: *required,
                },
            )?;
        }
        Operation::SetSourceCreatureSubtypeAndLoseKeyword { subtype, keyword } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            host.layers_set_creature_type_until_end_of_turn(state,catalog,&[source],subtype.clone())?;
            host.layers_add_until_end_of_turn(state,catalog,source,
                np_card_program::layer_spec::Modifier { remove_keywords:vec![*keyword], ..Default::default() })?;
            return Ok(completed(true));
        }
        Operation::ModifyEquippedPowerByPaidX => {
            let source = entry.object.source.ok_or_else(|| invalid_state("equipped modifier lost its source"))?;
            if !catalog.card(&entry.object.program.card).is_some_and(|card| {
                card.card_types.contains(&CardType::Artifact)
                    && card.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
            }) {
                return Err(invalid_state("paid attachment modifier requires its Equipment program"));
            }
            let power = i32::try_from(host.bindings_paid_announced_x(state, catalog, entry)?)
                .map_err(|_| invalid_state("equipped power exceeds its signed range"))?;
            let Some(attached_host) = host.attached_permanent_live_or_departed_attached_creature(state,catalog,source)? else {
                return Ok(completed(false));
            };
            if power == 0 {
                return Ok(completed(false));
            }
            return Ok(completed(host.modifiers_modify_target(
                state,catalog,entry,attached_host,&np_card_program::layer_spec::Modifier { power,..Default::default() },None,
            )?));
        }
        Operation::SetControllerCreatureBasesToHandSize => {
            return Ok(completed(host.layers_set_controller_creature_bases_to_hand_size(
                state, catalog, entry.object.controller,
            )?));
        }
        Operation::AddCountersAndCreatureSubtype { subtype, placements, .. } => {
            let subject = object_operand(target)?;
            commit_counter_legs(host, state, catalog, entry, placements.iter().map(|&(counter, amount)|
                ResolvedCounterLeg {
                    object: subject, counter, direction: CounterDirection::Place,
                    amount, cause: cause(entry),
                }).collect())?;
            return Ok(completed(host.layers_add_creature_subtype_persistent(state, catalog, subject, subtype.clone())?));
        }
        Operation::SetCreatureSubtypeSet { recipients, set, delta } => {
            use np_card_program::artifacts::instruction::SubtypeSetRecipients;
            let subjects = match recipients {
                SubtypeSetRecipients::OneCreature => vec![object_operand(target)?],
                SubtypeSetRecipients::TargetPlayersCreatures => {
                    let Some(Target::Player { seat }) = target else {
                        return Err(invalid_state("subtype set lost its target player"));
                    };
                    host.layers_select_battlefield(state, catalog, &np_card_program::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        controller: np_card_program::artifacts::ControllerRelation::ContextController,
                        ..Default::default()
                    }, MatchContext { controller: seat, source: None })?
                }
                SubtypeSetRecipients::UpToTwoCreatures => {
                    if single_declared_target_group_len(host, entry)? != Some(entry.object.targets.len())
                        || entry.object.targets.len() > 2
                    {
                        return Err(invalid_state("subtype set lost its up-to-two target group"));
                    }
                    let mut valid = Vec::new();
                    for index in 0..entry.object.targets.len() {
                        if let Some(object) = host.bindings_legal_bound_object(state, catalog, entry, index)? {
                            valid.push(object);
                        }
                    }
                    valid
                }
            };
            return Ok(completed(host.layers_add_creature_subtype_set_until_end_of_turn(
                state, catalog, &subjects, *set, *delta,
            )?));
        }
        Operation::ModifyTargetThroughNextTurn { target: slot, modifier } => {
            let subject = if slot.is_some() {
                object_operand(target)?
            } else {
                match single_declared_target_group_len(host, entry)? {
                    Some(0) if entry.object.targets.is_empty() => return Ok(completed(false)),
                    Some(1) if entry.object.targets.len() == 1 => {}
                    _ => return Err(invalid_state("next-turn modifier lost its up-to-one creature group")),
                }
                let Some(subject) = host.bindings_legal_bound_object(state, catalog, entry, 0)? else {
                    return Ok(completed(false));
                };
                subject
            };
            return Ok(completed(host.layers_add_modifier_through_next_turn(
                state, catalog, &[subject], entry.object.controller, modifier.clone(),
            )?));
        }
        Operation::ProtectCounteredPermanents => {
            return host.creature_modifiers_protect_countered(state, catalog, entry);
        }
        Operation::ApplyCreatureModifierPlan { plan } => {
            return host.creature_modifiers_apply_target(state, catalog, entry, plan);
        }
        Operation::ApplyCreatureCohortModifierPlan { plan } => {
            return host.creature_modifiers_apply_cohort(state, catalog, entry, *plan);
        }
        Operation::ModifySelectionThroughNextTurn { predicate, modifier } => {
            let recipients = host.layers_select_battlefield(state, catalog, predicate, MatchContext {
                controller: entry.object.controller, source: entry.object.source,
            })?;
            return Ok(completed(host.layers_add_modifier_through_next_turn(
                state, catalog, &recipients, entry.object.controller, modifier.clone(),
            )?));
        }
        Operation::ModifyCreatureUntilControllerNextTurn { change, .. } => {
            host.layers_add_until_controller_next_turn(
                state, catalog, object_operand(target)?, entry.object.controller, *change,
            )?;
        }
        Operation::GrantDeclarationRestriction {
            restriction: np_card_program::combat_spec::DeclarationRestriction::AttackResolvingControllerIfAble,
            ..
        } => {
            let rule = np_card_program::combat_spec::DeclarationRestriction::BoundAttackPlayer {
                defender: entry.object.controller,
            };
            host.layers_add_declaration_restriction_until_end_of_turn(
                state, catalog, object_operand(target)?, rule,
            )?;
        }
        Operation::GrantDeclarationRestriction { restriction, .. } => {
            host.layers_add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                object_operand(target)?,
                restriction.clone(),
            )?;
        }
        Operation::GrantSelfDeclarationRestriction { restriction } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            host.layers_add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                source,
                restriction.clone(),
            )?;
        }
        Operation::AddSourceTypesUntilEndOfTurn { types } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            host.layers_add_card_types_until_end_of_turn(
                state,
                catalog,
                source,
                types.clone(),
            )?;
        }
        Operation::GrantZoneObjectKeyword { keyword, .. } => {
            let subject = object_operand(target)?;
            host.layers_add_zone_object_keywords(state, catalog, subject, vec![*keyword])?;
            return Ok(completed(true));
        }
        Operation::ProhibitRegenerationThisTurn { .. } => {
            let subject = object_operand(target)?;
            if !state.regeneration_prohibited.contains(&subject) {
                state.regeneration_prohibited.push(subject);
            }
            return Ok(completed(true));
        }
        Operation::Regenerate { target } => {
            host.events_grant_regeneration_shield(state, catalog, entry, usize::from(*target))
                .map_err(|error| effect_error(entry, error))?;
        }
        Operation::RegenerateControlledCreatures => {
            return host.events_grant_controlled_regeneration_shields(state, catalog, entry)
                .map(completed).map_err(|error| effect_error(entry, error));
        }
        Operation::RegenerateSource => {
            let applied = host.events_grant_source_regeneration_shield(state, catalog, entry)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(applied));
        }
        Operation::CounterUnlessPaid { target, price } => {
            return host.conditional_counter_begin(state, entry, usize::from(*target), price);
        }
        Operation::CounterUnlessPaidAmount { target, amount, result } => {
            let generic = host.conditional_counter_dynamic_amount(state, catalog, entry, usize::from(*target), amount)?;
            if result.is_some() {
                let price = host.conditional_counter_generic_price(generic)?;
                return host.conditional_counter_begin(state, entry, usize::from(*target), &price);
            }
            return host.conditional_counter_begin_dynamic(state, entry, usize::from(*target), generic);
        }
        Operation::AddOneMana => return Ok(pending_effect(entry, PendingInstruction::EffectMana)),
        Operation::ChooseChampionExile { pair, predicate } => {
            return host.champion_start(state, catalog, entry, *pair, predicate);
        }
        Operation::SoulbondChoice => {
            return Ok(match host.soulbond_soulbondrequest_prepare(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Soulbond { request }),
                None => completed(false),
            });
        }
        Operation::Echo { price } => {
            return host.echo_begin(state, catalog, entry, price);
        }
        Operation::DistributeCounters { kind } => {
            return host.counter_placement_distribute_counters(state, catalog, entry, *kind);
        }
        Operation::SetAnnouncedTargetsTapped { .. } | Operation::UntapAndModifyAnnouncedCreatures { .. } => {
            let tapped = matches!(operation, Operation::SetAnnouncedTargetsTapped { tapped: true });
            if single_declared_target_group_len(host, entry)? != Some(entry.object.targets.len()) {
                return Err(invalid_state("announced tap lost its target group"));
            }
            let ability = resolution_ability(host, catalog, entry)?;
            let domains = instruction_target_bindings(host, catalog, ability, entry)?;
            let context = host.bindings_target_context(entry);
            let mut objects = Vec::new();
            for (requirement, target) in domains.into_iter().zip(&entry.object.targets) {
                if host.actions_target_is_legal(state, catalog, context, requirement, target)? {
                    objects.push(object_operand(Some(*target))?);
                }
            }
            if objects.is_empty() {
                return Ok(completed(false));
            }
            let changes = host.events_commit_ordinary_taps(
                state, catalog, &objects, tapped, np_rules_state_data::events::tap::CommittedTapCause::Effect,
            ).map_err(|error| effect_error(entry, error))?;
            if let Operation::UntapAndModifyAnnouncedCreatures { power, toughness } = operation {
                host.layers_add_until_end_of_turn_set(state, catalog, &objects, np_card_program::layer_spec::Modifier {
                    power: *power, toughness: *toughness, ..Default::default()
                })?;
                return Ok(completed(true));
            }
            return Ok(completed(!changes.is_empty()));
        }
        Operation::TapTarget { .. } | Operation::UntapTarget { .. } => {
            let changed = host.events_commit_ordinary_tap(
                state,
                catalog,
                object_operand(target)?,
                matches!(operation, Operation::TapTarget { .. }),
                np_rules_state_data::events::tap::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::TapWhileSourceControlled { optional } => {
            if *optional {
                match single_declared_target_group_len(host, entry)? {
                    Some(0) if entry.object.targets.is_empty() => return Ok(completed(false)),
                    Some(1) if entry.object.targets.len() == 1 => {}
                    _ => return Err(invalid_state("restraint lost its up-to-one creature group")),
                }
            } else if entry.object.targets.len() != 1 || !entry.triggered_target_groups.is_empty() {
                return Err(invalid_state("restraint lost its single creature target"));
            }
            let Some(subject) = host.bindings_legal_bound_object(state, catalog, entry, 0)? else {
                return Ok(completed(false));
            };
            // The tap still happens if the source left or changed controllers.
            // A legal, already tapped creature still receives the restraint.
            let mut changed = host.events_commit_ordinary_tap(
                state, catalog, subject, true, np_rules_state_data::events::tap::CommittedTapCause::Effect,
            ).map_err(|error| effect_error(entry, error))?.is_some();
            if let Some(source) = host.bindings_live_battlefield_source(state, entry)
                && state.object(source).is_ok_and(|card| card.controller == entry.object.controller)
            {
                changed |= host.state_lock_untap_while_source_controlled(state, 
                    subject, source, entry.object.controller,
                ).map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(changed));
        }
        Operation::TapTargetForManaValue => {
            return host.tap_state_tap_target_for_mana_value(state, catalog, entry);
        }
        Operation::TapSelectionWhileSourceRemainsTapped { predicate } =>
            return host.tap_state_tap_selection_while_source_remains_tapped(state, catalog, entry, predicate),
        Operation::TapTargetWhileSourceRemainsTapped { .. } => {
            let target_obj = object_operand(target)?;
            let mut changed = host.events_commit_ordinary_tap(
                state,
                catalog,
                target_obj,
                true,
                np_rules_state_data::events::tap::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            if let Some(source) = host.bindings_live_battlefield_source(state, entry) {
                let source_tapped = state.object(source).is_ok_and(|card| {
                    card.zone == Zone::Battlefield && !card.phased_out && card.tapped
                });
                if source_tapped {
                    let history = host.state_start_source_continuity(state, source)
                        .map_err(|error| effect_error(entry, error))?;
                    let locked = host.state_lock_untap_while_source_tapped(state, target_obj, source, history)
                        .map_err(|error| effect_error(entry, error))?;
                    changed |= locked;
                }
            }
            return Ok(completed(changed));
        }
        Operation::UntapTappedEntrant => {
            let (entrant, controller) = host.bindings_bound_entry_controller(state, entry)?;
            let receipt = entry.trigger_occurrence.ok_or_else(|| invalid_state("untap lost its entrant receipt"))?;
            if controller != entry.object.controller || !matches!(host.events_event_at(state, receipt.cause).map(|row| &row.kind),
                Some(EventKind::ZoneChanged { to: Some(arrived), details: Some(details), destination: Zone::Battlefield, .. })
                    if *arrived == entrant && details.entered_tapped == Some(true))
            {
                return Err(invalid_state("untap requires its exact tapped arrival"));
            }
            if !state.object(entrant).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            let changed = host.events_commit_public_tap_state_snapshot(state, catalog, &[entrant], false)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!changed.is_empty()));
        }
        Operation::UntapSource => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let changed = host.events_commit_ordinary_tap(
                state,
                catalog,
                source,
                false,
                np_rules_state_data::events::tap::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::AddCounters { kind, count, .. } => {
            place_counters(host, state, catalog, entry, object_operand(target)?, *kind, *count)?;
        }
        Operation::AddSourceCounters { kind, count } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            place_counters(host, state, catalog, entry, source, *kind, *count)?;
        }
        Operation::EntrantPower { effect } => {
            return resolve_entrant_power(host, state, catalog, entry, *effect, target);
        }
        Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. } => {
            let rule = host.counter_kind_choice_rule_for_operation(operation);
            let request = host.counter_kind_choice_counterkindchoice_read(state,catalog,entry,rule)?;
            return Ok(match request {
                Some(request) => pending_effect(entry, PendingInstruction::AdjustTargetCounterKinds { request }),
                None => completed(false),
            });
        }
        Operation::AddEventPlusOneCounters { amount } => {
            let Some((object, count)) = host.bindings_event_plus_one_counter_amount(state, catalog, entry, *amount)? else {
                return Ok(completed(false));
            };
            place_counters(host, state, catalog, entry, object, CounterKind::PlusOnePlusOne, count)?;
            return Ok(completed(true));
        }
        Operation::AddEventObjectCounters {
            binding,
            kind,
            count,
        } => {
            let Some(object) = host.bindings_event_counter_object(state, entry, *binding) else {
                return Ok(completed(false));
            };
            place_counters(host, state, catalog, entry, object, *kind, *count)?;
        }
        Operation::AddCountersAmount { kind, amount, .. } => {
            if resolution_ability(host, catalog, entry)?.is_some_and(|ability|
                host.conditional_counter_is_post_counter_power_tax(ability, &ability.target_groups))
                && host.bindings_legal_target_object(state, catalog, entry, 0)?.is_none()
            {
                return Ok(completed(false));
            }
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            place_counters(host, state, catalog, entry, object_operand(target)?, *kind, count)?;
        }
        Operation::AddSourceCountersAmount { kind, amount } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            place_counters(host, state, catalog, entry, source, *kind, count)?;
        }
        Operation::ExileTopWithTypeRewards { rewards } => {
            let arrivals = host.zone_results_exile_top_and_permit(
                state, catalog, entry, 2, false, np_card_program::artifacts::library::ImpulseDuration::ThisTurn,
            )?;
            let mut represented = [false; 2];
            for object in &arrivals {
                let card = state.object(*object).map_err(|error| effect_error(entry, error))?;
                if card.owner != entry.object.controller || card.zone != Zone::Exile || card.face_down {
                    return Err(invalid_state("exile reward lacks its public arrival"));
                }
                let facts = host.layers_current_characteristics(state, catalog, *object)?
                    .ok_or_else(|| invalid_state("exile reward lost its characteristics"))?;
                represented[usize::from(!facts.has_type(CardType::Land))] = true;
            }
            for (reward, earned) in rewards.iter().zip(represented) {
                if earned {
                    let token = reward.token_definition().ok_or_else(|| invalid_state("exile reward lost its token"))?;
                    create_token_for(host, state, catalog, entry, token, 1, None, false, false, None)?;
                }
            }
            return Ok(completed(!arrivals.is_empty()));
        }
        Operation::CreateToken {
            token,
            count,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            if let Some(RecipientRef::BattlefieldControllers { predicate }) = recipient
                && *count == 1 && !*tapped && !*attacking && cleanup.is_none()
            {
                let controllers = host.bindings_battlefield_controllers(state, catalog, entry, predicate)?;
                return host.tokens_create_for_controllers(state, catalog, entry, token, controllers);
            }
            if let Some(recipient @ RecipientRef::AllPlayersExceptTarget { .. }) = recipient {
                host.operation_validate(operation)?;
                let controllers = host.bindings_bound_player_set(state, entry, recipient)?;
                return host.tokens_create_for_controllers(state, catalog, entry, token, controllers);
            }
            return create_token_for(host, 
                state,
                catalog,
                entry,
                token,
                *count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
            );
        }
        Operation::CreateAttachedRoleToken { token, target: 1 } => {
            return Ok(completed(host.tokens_create_grouped_role(state, catalog, entry, token, 1)?));
        }
        Operation::CreateAttachedArmorToken { token, .. }
        | Operation::CreateAttachedRoleToken { token, .. } => {
            return Ok(completed(host.tokens_create_attached_role(
                state, catalog, entry, token, object_operand(target)?,
            )?));
        }
        Operation::CreateRoleOnSource { token } => {
            let Some(attached_host) = entry.object.source else { return Ok(completed(false)); };
            return Ok(completed(host.tokens_create_attached_role(state, catalog, entry, token, attached_host)?));
        }
        Operation::AddManaForEntryLandSubtype {color,subtype} => {
            return host.mana_op_execute_entry_land_subtype(state,catalog,entry,*color,subtype)
                .map(|effect| completed(effect.is_some()));
        }
        Operation::CreateTreasureForDamagedPlayersArtifacts { token } => {
            return host.damage_recipient_tokens_execute(state, catalog, entry, token);
        }
        Operation::CreateTokenThenAttachSource { token } => {
            host.tokens_create_then_attach(state, catalog, entry, token)?;
        }
        Operation::CreateTokenFightOpponents { token } => {
            return create_token_fight_opponents(host, state, catalog, entry, token);
        }
        Operation::Explore => {
            return Ok(completed(explore_source(host, state, catalog, entry)?));
        }
        Operation::RemoveChosenCounters { up_to_three, .. } => {
            let subject = object_operand(target)?;
            let Some(request) = host.counter_placement_counterremovalchoice_prepare(
                state, entry, subject, *up_to_three,
            )? else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(entry, PendingInstruction::RemoveCounters { request }));
        }
        Operation::ClearSourceCountersThenUntap { counter, minimum } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            if state.counter_kind_count(source, *counter)? < *minimum {
                return Ok(completed(false));
            }
            let removed = remove_counters_from_objects(host, state, catalog, entry, [source], Some(*counter))?;
            let untapped = host.events_commit_ordinary_tap(state, catalog, source, false, np_rules_state_data::events::tap::CommittedTapCause::Effect)
                .map_err(|error| effect_error(entry, error))?.is_some();
            return Ok(completed(removed || untapped));
        }
        Operation::RemoveAllSourceCounters { counter } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            return Ok(completed(remove_counters_from_objects(host, 
                state, catalog, entry, [source], Some(*counter),
            )?));
        }
        Operation::RemoveAllTargetCounters { counter, .. } => {
            let subject = object_operand(target)?;
            if !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            return Ok(completed(remove_counters_from_objects(host, state, catalog, entry, [subject], *counter)?));
        }
        Operation::RemoveAllOpponentPlayerCounters => {
            return host.counter_placement_clear_opponent_player_counters(state, catalog, entry)
                .map(completed);
        }
        Operation::RemoveAllCounters { predicate, counter } => {
            return Ok(completed(remove_all_counters(host, 
                state, catalog, entry, predicate, *counter,
            )?));
        }
        Operation::DrawEachPlayer { amount } => {
            if *amount == 0 {
                return Ok(completed(false));
            }
            let seats: Vec<SeatId> = state.live_seats().collect();
            if seats.is_empty() {
                return Ok(completed(false));
            }
            for seat in seats {
                publish_draws_to(host, state, catalog, entry, seat, *amount)?;
            }
        }
        Operation::DrawControllerAndOpponents {
            controller_amount,
            opponent_amount,
        } => {
            let actor = entry.object.controller;
            let plan: Vec<(SeatId, u32)> = host.scheduler_apnap_order(state)
                .into_iter()
                .map(|seat| {
                    let amt = if seat == actor {
                        *controller_amount
                    } else {
                        *opponent_amount
                    };
                    (seat, amt)
                })
                .collect();
            if plan.is_empty() {
                return Ok(completed(false));
            }
            return host.draws_start_many(state, catalog, entry, plan);
        }
        Operation::CreateTokenWithTemporaryHaste { token, count, cleanup } => {
            let created = host.tokens_create_with_flags(
                state, catalog, entry, token, entry.object.controller, *count,
                false, false, *cleanup, false,
            )?;
            if created.is_empty() {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn_set(state, catalog, &created, np_card_program::layer_spec::Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Haste],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            })?;
            return Ok(completed(true));
        }
        Operation::CreateTokenAttackThisCombat { token } => {
            host.tokens_create(
                state,
                catalog,
                entry,
                token,
                entry.object.controller,
                1,
                true,
            )?;
        }
        Operation::AnnouncedXTokenThreshold { minimum, body } => {
            let x = host.bindings_paid_announced_x(state, catalog, entry)?;
            if cause(entry).is_none() { return Err(invalid_state("token threshold lacks its paid cast event")); }
            let groups = if x >= *minimum { body.as_slice() } else { &body[..1] };
            return host.tokens_create_token_cohort(state, catalog, entry, groups, x);
        }
        Operation::EntryXTokenCohort { body } => {
            return host.tokens_create_entry_x_cohort(state, catalog, entry, body);
        }
        Operation::CreateTokensFromD20 { token, result } => {
            return host.token_die_execute(state, catalog, entry, token, *result);
        }
        Operation::CreateFoodByPaidToughness { token, amount } => {
            let toughness = host.amounts_signed_value(state, catalog, entry, amount)?;
            return create_token_for(host, 
                state, catalog, entry, token, if toughness >= 4 { 2 } else { 1 },
                None, false, false, None,
            );
        }
        Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            let count = host.amounts_token_quantity(state, catalog, entry, amount)?;
            return create_token_for(host, 
                state,
                catalog,
                entry,
                token,
                count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
            );
        }
        Operation::CreateTokenDynamicPT {
            token,
            amount,
            power_expr,
            toughness_expr,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            let def = catalog
                .token(token)
                .ok_or_else(|| invalid_state("missing token definition for dynamic P/T token"))?;
            let base_power = match power_expr {
                Some(expr) => host.tokens_token_base_stat(state, catalog, entry, expr)?,
                None => def.power.unwrap_or(0),
            };
            let base_toughness = match toughness_expr {
                Some(expr) => host.tokens_token_base_stat(state, catalog, entry, expr)?,
                None => def.toughness.unwrap_or(0),
            };
            return create_token_for_with_base_pt(host, 
                state,
                catalog,
                entry,
                token,
                count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
                Some((base_power, base_toughness)),
            );
        }
        Operation::Library { .. }
        | Operation::SelectFromHand { .. }
        | Operation::Sequence { .. }
        | Operation::Conditional { .. } => {
            return Err(invalid_state(
                "ordered operation requires the authenticated V4 path",
            ));
        }
        Operation::OptionalControlled { optional } => {
            if !host.optional_result_available(state, catalog, entry)? {
                return Ok(completed(false));
            }
            let actor = if optional.is_optional_declared_attacker_token() {
                host.tokens_declared_attack_actor(state, entry)?
            } else {
                host.batch_bound_player(state, catalog, entry, &optional.actor)?
            };
            let Some(actor) = actor else {
                return Ok(completed(false));
            };
            if let [child @ Operation::ApplyDelayedReferredObject {
                action: np_card_program::artifacts::instruction::DelayedFixedObjectAction::ReturnWhileSourcePresent,
            }] = optional.body.as_slice()
                && movement_proposals(host, state, catalog, entry, child, None)?.is_empty()
            {
                return Ok(completed(false));
            }
            if let [Operation::ReturnGraveyardAuraAttached { minimum_mana_value }] = optional.body.as_slice()
                && host.graveyard_aura_proposals(state, catalog, entry, *minimum_mana_value)?.is_empty()
            {
                return Ok(completed(false));
            }
            let request = host.optional_request_prepare_simple(entry, optional, actor)?;
            return Ok(pending_effect(
                entry,
                PendingInstruction::Optional { request },
            ));
        }
        Operation::CounterAbilityAndDestroySource => {
            let Some(Target::Stack { stack }) = target else {
                return Err(invalid_state("ability counter requires a stack target"));
            };
            return host.counter_followup_counter_ability_and_destroy_source(state, catalog, entry, stack);
        }
        Operation::MoveSpellOrPermanent { destination } => {
            use np_card_program::artifacts::instruction::MixedOwnerDestination;
            let Some(bound) = target else { return Ok(completed(false)); };
            let requirement = match destination {
                MixedOwnerDestination::Hand => TargetRequirement::Object {
                    predicate: ObjectPredicate { zones: vec![Zone::Stack, Zone::Battlefield], ..Default::default() },
                },
                MixedOwnerDestination::LibrarySecondFromTop => TargetRequirement::spell_or_nonland_permanent(),
            };
            if !host.actions_target_is_legal(state, catalog, host.bindings_target_context(entry), &requirement, &bound)? {
                return Ok(completed(false));
            }
            match bound {
                Target::Stack { stack } => return Ok(completed(
                    host.scheduler_move_spell_by_effect(catalog, state, entry, stack, *destination)?
                )),
                Target::Object { .. } => return start_zone_change(host, state, catalog, entry, operation, target, path),
                _ => return Err(invalid_state("mixed owner move requires a spell or permanent")),
            }
        }
        Operation::ReturnOpponentSpellOrNonlandToHand => {
            let Some(bound) = target else {
                return Err(invalid_state("opponent owner-hand return lacks its announced role"));
            };
            if !host.actions_target_is_legal(state, catalog, host.bindings_target_context(entry),
                &TargetRequirement::opponent_spell_or_nonland_permanent(), &bound)?
            {
                return Ok(completed(false));
            }
            match bound {
                Target::Stack { stack } => return Ok(completed(
                    host.scheduler_return_spell_to_hand(catalog, state, entry, stack)?
                )),
                Target::Object { .. } => return start_zone_change(host, state, catalog, entry, operation, target, path),
                _ => return Err(invalid_state("opponent owner-hand return requires a spell or permanent")),
            }
        }
        Operation::ReturnSpellToHand { or_creature } => {
            match target {
                Some(Target::Stack { stack }) => return Ok(completed(
                    host.scheduler_return_spell_to_hand(catalog, state, entry, stack)?
                )),
                Some(creature @ Target::Object { .. }) if *or_creature => {
                    if !host.actions_target_is_legal(state, catalog, host.bindings_target_context(entry),
                        &TargetRequirement::Creature, &creature)?
                    {
                        return Ok(completed(false));
                    }
                    return start_zone_change(host, state, catalog, entry, operation, target, path);
                }
                _ => return Err(invalid_state("spell return has an invalid target binding")),
            }
        }
        Operation::CounterStackTarget { .. }
        | Operation::CounterSpellIfColor { .. }
        | Operation::CounterSpellIf { .. } => {
            let Some(Target::Stack { stack }) = target else {
                return Err(invalid_state("counter operation requires a stack target"));
            };
            let destination = match operation {
                Operation::CounterStackTarget { destination, .. } => *destination,
                Operation::CounterSpellIf { condition, .. } => {
                    if !host.counter_followup_spell_condition_met(state, catalog, entry, stack, *condition)? {
                        return Ok(completed(false));
                    }
                    np_card_program::artifacts::instruction::CounterTargetDestination::Graveyard
                }
                Operation::CounterSpellIfColor { color, .. } => {
                    if !host.counter_followup_target_spell_has_color(state, catalog, entry, stack, *color)? {
                        return Ok(completed(false));
                    }
                    np_card_program::artifacts::instruction::CounterTargetDestination::Graveyard
                }
                _ => unreachable!(),
            };
            let dest = match destination {
                np_card_program::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    CounterDestination::Graveyard
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::Exile => {
                    CounterDestination::Exile
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    CounterDestination::OwnerHand
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    CounterDestination::OwnerLibraryTop
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    CounterDestination::OwnerLibraryBottom
                }
            };
            if dest == CounterDestination::Graveyard {
                let outcome = host.counter_followup_counter_target_with_destination(
                    catalog, state, entry, stack, dest,
                )?;
                let countered = matches!(outcome, CounterOutcome::Countered { .. });
                match outcome {
                    CounterOutcome::Countered { snapshot, .. }
                    | CounterOutcome::Uncounterable { snapshot } => {
                        host.counter_followup_record_snapshot(state, entry.id, snapshot)?;
                    }
                    CounterOutcome::Missing => {}
                }
                return Ok(completed(countered));
            }
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "non-graveyard counter destination requires artifact schema 6",
                ));
            }
            let outcome = host.counter_followup_counter_target_with_destination(
                catalog, state, entry, stack, dest,
            )?;
            let countered = matches!(outcome, CounterOutcome::Countered { .. });
            match outcome {
                CounterOutcome::Countered { snapshot, .. }
                | CounterOutcome::Uncounterable { snapshot } => {
                    host.counter_followup_record_snapshot(state, entry.id, snapshot)?;
                }
                CounterOutcome::Missing => {}
            }
            return Ok(completed(countered));
        }
        Operation::ControlledAttachmentSet { .. } => {
            let Some(recipient) = target else { return Ok(completed(false)); };
            let request = host.controlled_attachment_set_controlledattachmentchoice_prepare(state, catalog, entry, recipient)?;
            return Ok(match request {
                Some(request) => pending_effect(entry, PendingInstruction::ControlledAttachmentSet { request }),
                None => completed(false),
            });
        }
        Operation::AttachSource { .. } => {
            return Ok(completed(host.modifiers_attach_source(
                state,
                catalog,
                entry,
                object_operand(target)?,
            )?));
        }
        Operation::UnattachSource => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "source unattachment requires artifact schema 6",
                ));
            }
            return Ok(completed(host.modifiers_unattach_source(
                state, catalog, entry,
            )?));
        }
        Operation::DoubleTargetPowerAnnouncedX => {
            return Ok(completed(host.modifiers_double_target_power_by_announced_x(state, catalog, entry)?));
        }
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            return Ok(completed(host.modifiers_modify_target(
                state,
                catalog,
                entry,
                object_operand(target)?,
                modifier,
                condition.as_ref(),
            )?));
        }
        Operation::SuppressSourceSelfPrevention { ability } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let announcement = entry.public_announcement
                .ok_or_else(|| invalid_state("damage rule suspension lacks its activation announcement"))?;
            return Ok(completed(host.layers_suppress_source_damage_rule(
                state, catalog, source, ability.clone(), announcement,
            )?));
        }
        Operation::ModifyCreatureSelectionWhileSourceTapped { modifier } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let recipients = host.layers_select_battlefield(state, catalog, &ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }, MatchContext { controller: entry.object.controller, source: Some(source) })?;
            return Ok(completed(host.layers_add_while_source_tapped_set(
                state, catalog, source, &recipients, modifier.clone(),
            )?));
        }
        Operation::ModifyCreatureWhileSourceTapped { modifier, .. } => {
            let source = host.bindings_paid_tapped_activation_source(entry)?;
            let subject = object_operand(target)?;
            return Ok(completed(host.layers_add_while_source_tapped(
                state, catalog, source, subject, modifier.clone(),
            )?));
        }
        Operation::ModifyTargetSubtypes {
            subtypes, modifier, ..
        } => {
            let subject = object_operand(target)?;
            if !state
                .object(subject)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            host.layers_add_subtypes_and_modifier_until_end_of_turn(
                state,
                catalog,
                subject,
                subtypes.clone(),
                modifier.clone(),
            )?;
            return Ok(completed(true));
        }
        Operation::ModifySourceSubtypes { subtypes, modifier } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            host.layers_add_subtypes_and_modifier_until_end_of_turn(
                state, catalog, source, subtypes.clone(), modifier.clone(),
            )?;
            return Ok(completed(true));
        }
        Operation::ModifySource { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid source modifier"));
            }
            return Ok(completed(host.modifiers_modify_source(
                state, catalog, entry, modifier,
            )?));
        }
        Operation::ModifyTargetDynamic {
            target: slot,
            power,
            toughness,
            keywords,
            up_to,
            condition,
        } => {
            let resolved_target = if up_to.is_some() {
                let single_group_len = single_declared_target_group_len(host, entry)?;
                let slot_index = usize::from(*slot);
                if entry.object.targets.get(slot_index).is_none()
                    || single_group_len.is_some_and(|len| slot_index >= len)
                {
                    return Ok(completed(false));
                }
                match host.bindings_current_bound_target(state, entry, slot_index)? {
                    Some(bound) => Some(bound),
                    None => return Ok(completed(false)),
                }
            } else {
                target
            };
            let modifier = np_card_program::layer_spec::Modifier {
                granted_abilities: Vec::new(),
                power: host.amounts_signed_value(state, catalog, entry, power)?,
                toughness: host.amounts_signed_value(state, catalog, entry, toughness)?,
                keywords: keywords.clone(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid dynamic target modifier"));
            }
            return Ok(completed(host.modifiers_modify_target(
                state,
                catalog,
                entry,
                object_operand(resolved_target)?,
                &modifier,
                condition.as_ref(),
            )?));
        }
        Operation::ModifySourceDynamic {
            power,
            toughness,
            keywords,
        } => {
            let delta = if matches!(power, np_card_program::artifacts::quantity::AmountExpr::Captured(
                np_card_program::artifacts::quantity::BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: np_card_program::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
                }))
            {
                i32::try_from(host.amounts_token_quantity(state, catalog, entry, power)?)
                    .map_err(|_| invalid_state("target mana value exceeds signed modifier range"))?
            } else {
                host.amounts_signed_value(state, catalog, entry, power)?
            };
            let modifier = np_card_program::layer_spec::Modifier {
                granted_abilities: Vec::new(),
                power: delta,
                toughness: host.amounts_signed_value(state, catalog, entry, toughness)?,
                keywords: keywords.clone(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid dynamic source modifier"));
            }
            return Ok(completed(host.modifiers_modify_source(
                state, catalog, entry, &modifier,
            )?));
        }
        Operation::ModifyTurnedFaceUpCreature { power, toughness } => {
            return Ok(completed(host.modifiers_growth_of_turned_face_up_creature(
                state, catalog, entry, *power, *toughness,
            )?));
        }
        Operation::ModifySourceCharacteristics {
            protection_color,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            retain_types,
            retain_creature_subtypes,
            remove_all_abilities,
            persistent,
        } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let duration = if *persistent {
                np_card_program::layer_spec::Duration::ZoneObject
            } else {
                np_card_program::layer_spec::Duration::UntilEndOfTurn
            };
            let changed = host.layers_set_source_characteristics_with_protection(
                state,
                catalog,
                source,
                *protection_color,
                *base_power,
                *base_toughness,
                card_types.clone(),
                colors.clone(),
                subtypes.clone(),
                keywords.clone(),
                *retain_types,
                *retain_creature_subtypes,
                *remove_all_abilities,
                duration,
            )?;
            return Ok(completed(changed));
        }
        Operation::AnimateAnnouncedLand { base, subtype, keywords } => {
            return host.land_animation_execute_announced(state, catalog, entry, base, subtype, keywords);
        }
        Operation::AnimateSourceLand { base, color, subtype, keywords } => {
            return host.land_animation_execute(state, catalog, entry, *base, *color, subtype, keywords);
        }
        Operation::SetControlledCreatureBaseToX { amount, all_creature_types } => {
            let changed = host.creature_modifiers_set_controller_base_to_x(
                state, catalog, entry, amount, *all_creature_types,
            )?;
            return Ok(completed(changed));
        }
        Operation::ModifySelectionCharacteristics {
            predicate,
            target_player,
            until_controller_next_turn,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            retain_types,
            retain_creature_subtypes,
            remove_all_abilities,
        } => {
            let controller = if target_player.is_some() {
                let Some(Target::Player { seat }) = target else {
                    return Ok(completed(false));
                };
                seat
            } else {
                entry.object.controller
            };
            let duration = if *until_controller_next_turn {
                let player = entry.object.controller;
                let turns_begun = state.player(player).map_err(Error::from)?.turns_begun;
                np_card_program::layer_spec::Duration::UntilPlayersNextTurn { player, turns_begun }
            } else {
                np_card_program::layer_spec::Duration::UntilEndOfTurn
            };
            // Freeze recipients once, before any ability loss can change the set.
            let source = entry.object.source;
            let matches = host.layers_select_battlefield(
                state,
                catalog,
                predicate,
                MatchContext {
                    controller,
                    source,
                },
            )?;
            let mut changed = false;
            let mut additions = subtypes.clone();
            if target_player.is_some() && let Some(names) = additions.take() {
                let [name] = names.as_slice() else {
                    return Err(invalid_artifact("targeted form needs one creature type"));
                };
                changed = host.layers_set_creature_type_until_end_of_turn(
                    state, catalog, &matches, name.clone(),
                )?;
            }
            for object in matches {
                if host.layers_set_source_characteristics_for_duration(
                    state,
                    catalog,
                    object,
                    *base_power,
                    *base_toughness,
                    card_types.clone(),
                    colors.clone(),
                    additions.clone(),
                    keywords.clone(),
                    *retain_types,
                    *retain_creature_subtypes,
                    *remove_all_abilities,
                    duration,
                )? {
                    changed = true;
                }
            }
            return Ok(completed(changed));
        }
        Operation::ModifyTargetCharacteristics {
            until_controller_next_turn,
            derived_base,
            persistent,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            retain_types,
            retain_creature_subtypes,
            remove_all_abilities,
            ..
        } => {
            let subject = if *until_controller_next_turn {
                if entry.object.targets.is_empty() {
                    return Ok(completed(false));
                }
                if entry.object.targets.len() != 1 || single_declared_target_group_len(host, entry)? != Some(1) {
                    return Err(invalid_state("optional artifact animation has inconsistent targets"));
                }
                let Some(bound) = host.bindings_current_bound_target(state, entry, 0)? else {
                    return Ok(completed(false));
                };
                let object = object_operand(Some(bound))?;
                if !host.layers_current_characteristics(state, catalog, object)?.is_some_and(|facts| {
                    facts.has_type(np_card_program::artifacts::CardType::Artifact)
                        && !facts.has_type(np_card_program::artifacts::CardType::Creature)
                }) {
                    return Ok(completed(false));
                }
                object
            } else {
                object_operand(target)?
            };
            if !state
                .object(subject)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let snapshot = derived_base.as_ref()
                .map(|amount| host.amounts_signed_value(state, catalog, entry, amount))
                .transpose()?;
            let duration = if *until_controller_next_turn {
                let controller = entry.object.controller;
                np_card_program::layer_spec::Duration::UntilControllerNextTurn {
                    controller, turns_begun: state.player(controller).map_err(invalid_state)?.turns_begun,
                }
            } else if *persistent {
                np_card_program::layer_spec::Duration::ZoneObject
            } else {
                np_card_program::layer_spec::Duration::UntilEndOfTurn
            };
            let changed = host.layers_set_source_characteristics_for_duration(
                state,
                catalog,
                subject,
                snapshot.or(*base_power),
                snapshot.or(*base_toughness),
                card_types.clone(),
                colors.clone(),
                subtypes.clone(),
                keywords.clone(),
                *retain_types,
                *retain_creature_subtypes,
                *remove_all_abilities,
                duration,
            )?;
            return Ok(completed(changed));
        }
        Operation::ModifySourceAttachment {
            relation: _,
            modifier,
        } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid source attachment modifier"));
            }
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(attached_host) = host.attached_permanent_resolve_attached_permanent(
                state, catalog, source, &[], None,
            )?
            else {
                return Ok(completed(false));
            };
            let changed = host.modifiers_modify_target(state, catalog, entry, attached_host, modifier, None)?;
            return Ok(completed(changed));
        }
        Operation::UntapSourceAttachment { relation: _ } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let changed =
                host.attached_permanent_untap_attached(state, catalog, entry, source, &[], None)?;
            return Ok(completed(changed));
        }
        Operation::RegenerateSourceAttachment { relation: _ } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let applied =
                host.attached_permanent_regenerate_attached(state, catalog, entry, source, &[], None)?;
            return Ok(completed(applied));
        }
        Operation::AddCountersToAttached {
            target: relation,
            kind,
            amount,
            required_color,
        } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                if matches!(relation, np_card_program::artifacts::instruction::SourceAttachmentRelation::EnchantedObject)
                    && catalog.schema_version() >= 6
                    && resolution_ability(host, catalog, entry)?.is_some_and(|ability| {
                        matches!(&ability.kind, np_card_program::artifacts::AbilityKind::Activated { activation }
                            if activation.requirements.source_payment == Some(
                                np_card_program::artifacts::activation_requirements::ActivationSourcePayment::ReturnToOwnerHand
                            ))
                    })
                {
                    return Ok(completed(host.attached_permanent_add_counters_after_source_return(
                        state, catalog, entry, *kind, *amount,
                    )?));
                }
                return Ok(completed(false));
            };
            let required_types = if required_color.is_some() { &[CardType::Creature][..] } else { &[] };
            let receipts = host.attached_permanent_add_counters_attached(
                state, catalog, entry, source, required_types, *required_color, *kind, *amount,
            )?;
            return Ok(completed(!receipts.is_empty()));
        }
        Operation::GrantSourceAttachmentDeclarationRestriction {
            relation: _,
            restriction,
        } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(attached_host) = host.attached_permanent_resolve_attached_permanent(
                state, catalog, source, &[], None,
            )?
            else {
                return Ok(completed(false));
            };
            host.layers_add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                attached_host,
                restriction.clone(),
            )?;
            return Ok(completed(true));
        }
        Operation::ModifySelection {
            predicate,
            modifier,
        } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid selection modifier"));
            }
            return Ok(completed(host.modifiers_modify_selection(
                state, catalog, entry, predicate, modifier,
            )?));
        }
        Operation::ModifyControllerCreaturesThenUntap { power, toughness } => {
            return Ok(completed(host.selection_targets_modify_controller_then_untap(
                state, catalog, entry, *power, *toughness, None,
            )?));
        }
        Operation::ModifyControllerSubtypesThenUntap { subtypes, power, toughness } => {
            return Ok(completed(host.selection_targets_modify_controller_then_untap(
                state, catalog, entry, *power, *toughness, Some(subtypes),
            )?));
        }
        Operation::ModifyTargetBoundSelection {
            selector,
            modifier,
            untap,
        } => {
            return Ok(completed(
                host.selection_targets_modify_target_bound_selection(
                    state, catalog, entry, selector, modifier, *untap,
                )?,
            ));
        }
        Operation::ModifySelectionAsymmetric { predicate, power, toughness, keywords } => {
            // Read both operands before changing the first recipient.
            let modifier = np_card_program::layer_spec::Modifier {
                power: host.amounts_signed_value(state, catalog, entry, power)?,
                toughness: host.amounts_signed_value(state, catalog, entry, toughness)?,
                keywords: keywords.clone(),
                granted_abilities: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            modifier.validate()?;
            return Ok(completed(host.modifiers_modify_selection(
                state, catalog, entry, predicate, &modifier,
            )?));
        }
        Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        } => {
            let delta = match amount {
                AmountExpr::PublicQuery {
                    quantity,
                    read: ObjectRead::Current,
                } if matches!(quantity.reduction, QueryReduction::Maximum(_)) => {
                    host.amounts_snapshot_maximum_stat(state, catalog, entry, quantity)?.raw
                }
                _ => host.amounts_signed_value(state, catalog, entry, amount)?,
            };
            let modifier = np_card_program::layer_spec::Modifier {
                granted_abilities: Vec::new(),
                power: delta,
                toughness: delta,
                keywords: keywords.clone(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid dynamic selection modifier"));
            }
            return Ok(completed(host.modifiers_modify_selection(
                state, catalog, entry, predicate, &modifier,
            )?));
        }
        Operation::CreateTokenCopyBatch { subjects } => {
            return host.tokens_create_controlled_token_copies(state, catalog, entry, *subjects);
        }
        Operation::CreateTokenCopy {
            target,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
            origin,
            copy_exception,
            temporary_keywords,
            keyword_duration,
        } => {
            return create_token_copy(host, 
                state,
                catalog,
                entry,
                *target,
                amount,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
                *origin,
                copy_exception.as_ref(),
                temporary_keywords,
                *keyword_duration,
            );
        }
        Operation::OfferFlexibleManaPayment { cost, .. } => {
            let request = host.optional_optionalmanarequest_prepare_flexible(entry, path.clone(), *cost)?;
            return Ok(pending_effect(entry, PendingInstruction::OptionalMana { request }));
        }
        Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "optional mana payment requires artifact schema 6",
                ));
            }
            let Some(request) = host.optional_optionalmanarequest_prepare(
                state,
                entry,
                path.clone(),
                payer,
                price,
                then_body,
                else_body,
            )?
            else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(
                entry,
                PendingInstruction::OptionalMana { request },
            ));
        }
        Operation::ChooseCardsApnap { selection } => {
            if let Some(ability) = resolution_ability(host, catalog, entry)?
                && matches!(ability.instructions.as_slice(),
                    [first, Operation::CreateAttachedRoleToken { target: 1, .. }] if first == operation)
                && np_card_program::artifacts::target_plan::wicked_role_leading_effect(&ability.target_groups)
                    .as_ref() == Some(operation)
            {
                let [target @ Target::Player { .. }] = host.bindings_bound_target_group(entry, 0)? else {
                    return Err(invalid_state("Wicked Role spell lost its mandatory opponent group"));
                };
                if !host.actions_target_is_legal(state, catalog, host.bindings_target_context(entry),
                    &TargetRequirement::OpponentPlayer, target)?
                {
                    return Ok(completed(false));
                }
            }
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "APNAP card selection requires artifact schema 6",
                ));
            }
            selection.validate()?;
            match host.private_selection_apnapchoice_begin_with_payments(state, catalog, entry, path.clone())? {
                ApnapStep::Draw(progress) => return Ok(*progress),
                ApnapStep::Complete(applied) => return Ok(completed(applied)),
                ApnapStep::AwaitingSeat(request) => {
                    return Ok(pending_effect(entry, PendingInstruction::Apnap { request }));
                }
                ApnapStep::AwaitingMove(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request },
                    ));
                }
            }
        }
        Operation::TombChoice { room } => {
            return host.tomb_begin(state, catalog, entry, path.clone(), *room);
        }
        Operation::CommittedSacrifice { spec } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "committed sacrifice requires artifact schema 6",
                ));
            }
            spec.validate()?;
            match host.committed_sacrifice_begin(state, catalog, entry, path.clone())? {
                SacrificeStep::Complete(applied) => {
                    return Ok(completed(applied));
                }
                SacrificeStep::Pending(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::CommittedSacrifice { request },
                    ));
                }
            }
        }
        Operation::SolveCase => {
            return host.cases_resolve_solve(state, catalog, entry);
        }
        Operation::FlipSourcePermanent => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            let applied = host.state_flip_permanent(state, catalog, source)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(applied));
        }
        Operation::Transform { target } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("transform requires artifact schema 6"));
            }
            return host.designations_execute_transform_operation(
                state, catalog, entry, *target, None,
            );
        }
        Operation::TransformSubtypeSet { subtype } => {
            return host.designations_execute_transform_subtype_set(state, catalog, entry, subtype);
        }
        Operation::MadnessCastChoice { .. } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "madness cast choice requires artifact schema 6",
                ));
            }
            let Some(exiled_object) = entry.object.source else {
                return Ok(completed(false));
            };
            if host.state_validate_madness_exiled_card(state, entry.object.controller, exiled_object)
                .is_err()
                || !host.state_has_live_madness(state, entry.object.controller, exiled_object)
            {
                return Ok(completed(false));
            }
            host.zone_results_validate_madness_cast_choice(
                state,
                catalog,
                entry,
                path,
                exiled_object,
                false,
            )?;
            return Ok(pending_effect(
                entry,
                PendingInstruction::MadnessCast {
                    exiled_object,
                    path: path.clone(),
                },
            ));
        }
        Operation::ModifyBoundAttacker { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid bound attacker modifier"));
            }
            let np_rules_state_data::events::occurrences::TriggerContext::Attack { attacker, .. } = entry.trigger_context else {
                return Err(invalid_state(
                    "bound attacker modifier requires an attack trigger context",
                ));
            };
            if modifier.is_empty()
                || !state
                    .object(attacker)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn(state, catalog, attacker, modifier.clone())?;
        }
        Operation::ModifyBoundAttackerDynamic {
            per,
            power,
            toughness,
            keywords,
        } => {
            if let Some(count) = per {
                return Ok(completed(host.modifiers_modify_counted_attacker(state, catalog, entry, *count)?));
            }
            return Ok(completed(host.modifiers_modify_bound_attacker_dynamic(
                state,
                catalog,
                entry,
                power,
                toughness,
                keywords,
            )?));
        }
        Operation::ModifyBlockedAttacker { modifier }
        | Operation::ModifyBlockCounterpart { modifier } => {
            let event = entry.trigger_occurrence
                .ok_or_else(|| invalid_state("block occurrence modifier requires its committed receipt"))?
                .cause;
            let blocked_attacker = matches!(operation, Operation::ModifyBlockedAttacker { .. });
            let target = match (entry.trigger_context, host.events_event_at(state, event).map(|row| &row.kind)) {
                (np_rules_state_data::events::occurrences::TriggerContext::BlockPair { event: bound, pair },
                    Some(EventKind::Combat(np_rules_state_data::combat::CombatEvent::BlockingPairs { pairs, .. })))
                    if bound == event =>
                {
                    let row = pairs.get(pair as usize)
                        .ok_or_else(|| invalid_state("block occurrence modifier pair is out of bounds"))?;
                    if blocked_attacker {
                        row.attacker
                    } else if entry.object.source == Some(row.attacker) {
                        row.blocker
                    } else if entry.object.source == Some(row.blocker) {
                        row.attacker
                    } else {
                        return Err(invalid_state("block counterpart modifier source is outside the pair"));
                    }
                }
                (np_rules_state_data::events::occurrences::TriggerContext::None,
                    Some(EventKind::AttackerBecameBlocked { attacker, controller, .. }))
                    if blocked_attacker && *controller == entry.object.controller => *attacker,
                _ => return Err(invalid_state("block occurrence modifier lacks its exact blocking event")),
            };
            if !state.object(target).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn(state, catalog, target, modifier.clone())?;
        }
        Operation::ModifyBoundPowerCostPermanent { modifier } => {
            return Ok(completed(host.modifiers_modify_power_cost_permanent(state, catalog, entry, modifier)?));
        }
        Operation::GrantBoundEntrantHasteUntilNextTurn => {
            let (object, _) = host.bindings_bound_entry_controller(state, entry)?;
            if !state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            return Ok(completed(host.layers_add_modifier_through_next_turn(
                state, catalog, &[object], entry.object.controller, np_card_program::layer_spec::Modifier {
                    keywords: vec![Keyword::Haste], ..np_card_program::layer_spec::Modifier::default()
                },
            )?));
        }
        Operation::ModifyBoundEntryObject { modifier } => {
            return Ok(completed(host.modifiers_modify_bound_entry_object(
                state,
                catalog,
                entry,
                modifier,
            )?));
        }
        Operation::GrantMenaceToAttackRecipientGroup => {
            let np_rules_state_data::events::occurrences::TriggerContext::Attack { declaration, member, attacker, recipient } =
                entry.trigger_context
            else {
                return Err(invalid_state("attack recipient group modifier requires a declaration"));
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration) {
                return Err(invalid_state("attack recipient group modifier lacks its receipt"));
            }
            let Some(EventKind::Combat(np_rules_state_data::combat::CombatEvent::AttackersDeclared {
                declaration: Some(decl), ..
            })) = host.events_event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state("attack recipient group modifier has no saved declaration"));
            };
            let member = member as usize;
            if !decl.members.get(member).is_some_and(|row| {
                row.facts.reference == attacker && row.recipient == recipient
                    && row.facts.has_type(CardType::Creature)
            }) || decl.members[..member].iter().any(|prior| {
                prior.recipient == recipient && prior.facts.has_type(CardType::Creature)
            }) || match recipient { np_rules_state_data::combat::aims::AttackRecipient::Player(p) => p, np_rules_state_data::combat::aims::AttackRecipient::Object(o) => o.defending_player } == entry.object.controller
                || matches!(recipient, np_rules_state_data::combat::aims::AttackRecipient::Object(object)
                    if object.permanent.kind != np_rules_state_data::combat::aims::AttackedPermanentKind::Planeswalker)
            {
                return Err(invalid_state("attack recipient group modifier has the wrong representative"));
            }
            let recipients = decl.members[member..].iter()
                .filter(|row| row.recipient == recipient && row.facts.has_type(CardType::Creature)
                    && state.object(row.facts.reference).is_ok_and(|card| {
                        card.zone == Zone::Battlefield && !card.phased_out
                    }))
                .map(|row| row.facts.reference)
                .collect::<Vec<_>>();
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn_set(state, catalog, &recipients, np_card_program::layer_spec::Modifier {
                keywords: vec![Keyword::Menace],
                ..np_card_program::layer_spec::Modifier::default()
            })?;
        }
        Operation::ShareCombatKeywords { suite } => {
            return host.keyword_share_execute(state, catalog, entry, *suite);
        }
        Operation::ModifyAttackersWithArtifactEntryBonus { subtype, base, bonus } => {
            return host.attack_modifiers_modify_attackers_with_artifact_entry_bonus(state, catalog, entry, subtype, base, bonus);
        }
        Operation::ModifyOtherCreaturesAttackingOpponents { modifier } => {
            return host.attack_modifiers_other_creatures_attacking_opponents(state, catalog, entry, modifier);
        }
        Operation::ModifyOtherDeclaredAttackers { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid other attackers modifier"));
            }
            let np_rules_state_data::events::occurrences::TriggerContext::Attack {
                declaration,
                attacker,
                ..
            } = entry.trigger_context
            else {
                return Err(invalid_state(
                    "other declared attackers modifier requires an attack trigger context",
                ));
            };
            // Mirrors `np_rules_state_data::events::combat_observers::other_declared_attackers` (private module).
            let Some(EventKind::Combat(
                np_rules_state_data::combat::CombatEvent::AttackersDeclared {
                    declaration: Some(decl),
                    ..
                },
            )) = host.events_event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "attack observer requires an admitted AttackersDeclared event",
                ));
            };
            if !decl
                .members
                .iter()
                .any(|member| member.facts.reference == attacker)
            {
                return Err(invalid_state(
                    "attacker is absent from the committed declaration",
                ));
            }
            let recipients: Vec<ObjectRef> = decl
                .members
                .iter()
                .map(|member| member.facts.reference)
                .filter(|&other| {
                    other != attacker
                        && state
                            .object(other)
                            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                })
                .collect();
            if recipients.is_empty() || modifier.is_empty() {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
        }
        Operation::ModifySourcePerDistinctDefendingPlayer => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let np_rules_state_data::events::occurrences::TriggerContext::Attack { declaration, .. } = entry.trigger_context else {
                return Err(invalid_state(
                    "melee modifier requires an attack trigger context",
                ));
            };
            // Mirrors `np_rules_state_data::events::combat_observers::distinct_defending_players_attacked` (private module).
            let Some(EventKind::Combat(
                np_rules_state_data::combat::CombatEvent::AttackersDeclared {
                    declaration: Some(decl),
                    ..
                },
            )) = host.events_event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "attack observer requires an admitted AttackersDeclared event",
                ));
            };
            let players: std::collections::BTreeSet<SeatId> = decl
                .members
                .iter()
                .filter_map(|member| match member.recipient {
                    np_rules_state_data::combat::aims::AttackRecipient::Player(seat) => Some(seat),
                    np_rules_state_data::combat::aims::AttackRecipient::Object(_) => None,
                })
                .collect();
            let delta = i32::try_from(players.len()).map_err(|_| {
                invalid_state("distinct defending player count exceeds i32 range")
            })?;
            if delta == 0 {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn(
                state,
                catalog,
                source,
                np_card_program::layer_spec::Modifier {
                    granted_abilities: Vec::new(),
                    power: delta,
                    toughness: delta,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )?;
        }
        Operation::ModifySourcePerExtraBlocker { amount, shrink } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let blocker_count = host.combat_blocker_count(state, source);
            let extra = i32::try_from(blocker_count.saturating_sub(1))
                .map_err(|_| invalid_state("extra blocker count exceeds i32 range"))?;
            if extra == 0 {
                return Ok(completed(false));
            }
            let [power, toughness] = match shrink {
                Some(shrink) => *shrink,
                None => [i32::try_from(*amount)
                    .map_err(|_| invalid_state("extra blocker bonus exceeds i32 range"))?; 2],
            };
            let scale = |delta: i32| extra.checked_mul(delta)
                .ok_or_else(|| invalid_state("extra blocker modifier exceeds i32 range"));
            host.layers_add_until_end_of_turn(
                state,
                catalog,
                source,
                np_card_program::layer_spec::Modifier {
                    granted_abilities: Vec::new(),
                    power: scale(power)?,
                    toughness: scale(toughness)?,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )?;
        }
        Operation::ProhibitUntapSnapshot { scope } => {
            return host.tap_state_execute_freeze_snapshot(state, catalog, entry, *scope);
        }
        Operation::ProhibitSourceUntapDuringActorsNextUntap => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            host.state_prohibit_actor_untap(state, source, entry.object.controller)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::ProhibitControllerLandsNextUntap => {
            StateMoreExt::player_mut(state, entry.object.controller)?.lands_prohibited_next_untap = true;
            return Ok(completed(true));
        }
        Operation::ProhibitNextUntap { steps, .. } => {
            host.state_prohibit_next_untap(state, object_operand(target)?, *steps)
                .map_err(|error| effect_error(entry, error))?;
        }
        Operation::Bolster { .. }
        | Operation::BolsterArtifactTokenNames
        | Operation::BolsterTappedCreatures => {
            let (amount, candidates) = bolster_options(host, state, catalog, entry, operation)?;
            if amount == 0 || candidates.is_empty() { return Ok(completed(false)); }
            if candidates.len() > 1 {
                return Ok(pending_effect(entry, PendingInstruction::BolsterTie {
                    actor: entry.object.controller, candidates, amount, path: path.clone(),
                }));
            }
            place_counters(host, state, catalog, entry, candidates[0], CounterKind::PlusOnePlusOne, amount)?;
        }
        Operation::AcquireMonarch { recipient } => {
            let Some(player) = host.batch_bound_player(state, catalog, entry, recipient)? else {
                return Ok(completed(false));
            };
            if !state.player(player).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let mut designations = std::mem::take(StateMoreExt::designations_mut(state));
            let result = host.state_execute_monarch(
                state,
                catalog,
                &mut designations,
                player,
                Some(entry),
            );
            *StateMoreExt::designations_mut(state) = designations;
            return Ok(completed(result?));
        }
        Operation::PlacePlayerCounters {
            recipient,
            counter,
            amount,
        } => {
            return host.counter_placement_execute_place_player_counters(
                state, catalog, entry, recipient, counter, *amount,
            );
        }
        Operation::PlaceCountersOnTargetPlayerSet { target, predicate, kind, count } => {
            return host.counter_placement_execute_target_player_counters_on_set(
                state, catalog, entry, *target, predicate, *kind, *count,
            );
        }
        Operation::PlaceCountersThenFollowup { followup } => {
            return host.counter_placement_execute_captured_set(state, catalog, entry, *followup);
        }
        Operation::PlaceCounterGroup { include_source, kind, count } => {
            return host.counter_placement_execute_counter_group(state, catalog, entry, *include_source, *kind, *count);
        }
        Operation::CounterQualifiedAttackers => {
            return host.counter_placement_counter_qualified_attackers(state, catalog, entry);
        }
        Operation::CounterControlledCreaturesByPowerAboveBase => {
            return host.counter_placement_execute_controller_power_above_base_counters(state, catalog, entry);
        }
        Operation::CounterOtherCreaturesByToughness | Operation::CounterCreaturesThatAttacked => {
            return host.counter_placement_execute_creature_counter_rule(state, catalog, entry, operation);
        }
        Operation::DoubleEnchantedPlusCounters | Operation::CounterEquippedCreatureBySubtype
        | Operation::CounterEnchantedPermanentByEntryX => {
            return Ok(completed(host.attached_permanent_apply_bound_counter_rule(
                state, catalog, entry, operation,
            )?));
        }
        Operation::CounterSourceByArrivalCount => {
            let count = host.events_bound_zone_cohort_count(state, entry)
                .map_err(|error| effect_error(entry, error))?;
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            place_counters(host, state, catalog, entry, source, CounterKind::PlusOnePlusOne, count)?;
        }
        Operation::AddDoublePlusCountersAndGainLife { target } => {
            return host.counter_placement_add_double_plus_counters_and_gain_life(state, catalog, entry, *target);
        }
        Operation::PlaceCountersOnSet {
            predicate,
            kind,
            count,
        } => {
            return host.counter_placement_execute_place_counters_on_set(
                state, catalog, entry, predicate, *kind, *count,
            );
        }
        Operation::DoubleCountersOnSet { predicate, kind } => {
            return host.counter_placement_execute_double_counters_on_set(
                state, catalog, entry, predicate, *kind,
            );
        }
        Operation::PlacePlayerCountersAmount {
            recipient,
            counter,
            amount,
        } => {
            let resolved = host.amounts_magnitude(state, catalog, entry, amount)?;
            return host.counter_placement_execute_place_player_counters(
                state, catalog, entry, recipient, counter, resolved,
            );
        }
        Operation::PlaceCountersOnSetAmount {
            predicate,
            kind,
            amount,
        } => {
            let resolved = host.amounts_magnitude(state, catalog, entry, amount)?;
            return host.counter_placement_execute_place_counters_on_set(
                state, catalog, entry, predicate, *kind, resolved,
            );
        }
        Operation::OfferOptionalPayment {
            payer,
            cost,
            then_body,
            else_body,
            mandatory,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "optional payment requires artifact schema 6",
                ));
            }
            if matches!(cost, np_card_program::artifacts::instruction::OptionalPaymentCost::PayEnergyForTargetManaValue)
                && !host.optional_payment_optionalpaymentrequest_is_payable(state, catalog, entry, payer, cost)?
            {
                return Ok(completed(false));
            }
            let Some(request) = host.optional_payment_optionalpaymentrequest_prepare(
                state,
                entry,
                path.clone(),
                payer,
                cost,
                then_body,
                else_body,
                *mandatory,
            )?
            else {
                return Ok(completed(false));
            };
            if *mandatory
                && !host.optional_payment_optionalpaymentrequest_is_payable(
                    state, catalog, entry, payer, cost,
                )?
            {
                return host.optional_payment_optionalpaymentrequest_resolve_unpayable_mandatory(
                    state, catalog, entry, path,
                );
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::OptionalPayment { request },
            ));
        }
        Operation::EncodeCipher => return host.cipher_start_encode(state, catalog, entry),
        Operation::CastEncodedCopy => return host.cipher_start_copy(state, catalog, entry),
        Operation::LinkedExileSetup { lifetime, subject } => {
            return host.linked_exile_start_linked_exile_setup(
                state, catalog, entry, *lifetime, subject, path,
            );
        }
        Operation::TapPublicSetAndProhibitUntap {
            predicate, target_player, use_target_player_untap,
        } => {
            return host.tap_state_execute_untap_snapshot(
                state, catalog, entry, predicate, *target_player, *use_target_player_untap,
            );
        }
        Operation::TapTargetPlayerLandsAndEmptyMana { target } => {
            return host.tap_state_execute_tap_lands_and_empty_mana(state, catalog, entry, *target);
        }
        Operation::SetPublicTapState {
            predicate,
            tapped,
            exclude_source,
            target_player,
        } => {
            return host.tap_state_execute(
                state,
                catalog,
                entry,
                predicate,
                *tapped,
                *exclude_source,
                *target_player,
            );
        }
        Operation::ScheduleExtraCombat { plan } => {
            return host.extra_combat_execute(state, catalog, entry, path, *plan);
        }
        Operation::MoveToOwnerLibrary { target, position } => {
            return host.move_library_execute_move_to_owner_library(
                state,
                catalog,
                entry,
                *target,
                *position,
                Some(path),
            );
        }
        Operation::PutGraveyardTargetsInLibrary { position, scope } => {
            if *scope == np_card_program::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer {
                return start_zone_change(host, state, catalog, entry, operation, None, path);
            }
            return host.put_graveyard_targets_in_library_execute(
                state,
                catalog,
                entry,
                *position,
                *scope,
                Some(path),
            );
        }
        Operation::MoveSourceToOwnerZone {
            destination,
            position,
        } => {
            return host.move_library_execute_move_source_to_owner_zone(
                state,
                catalog,
                entry,
                *destination,
                *position,
                Some(path),
            );
        }
        Operation::DiscardRandomAmount { amount } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 { return Ok(completed(false)); }
            return host.discard_hands_execute(state, catalog, entry, path,
                &RecipientRef::AnnouncedTarget { slot: 0 }, Some(count));
        }
        Operation::DiscardHands {
            players,
            random_count,
        } => {
            return host.discard_hands_execute(state, catalog, entry, path, players, random_count.map(u32::from));
        }
        Operation::OptionalWholeHandRedraw { plan } => {
            return host.discard_hands_optional_begin(state, catalog, entry, path, *plan);
        }
        Operation::DiscardHandsDrawGreatest => {
            return host.discard_hands_execute_wheel(
                state, catalog, entry, path, &RecipientRef::AllPlayers, 0, true,
            );
        }
        Operation::ShuffleHandThenDraw { all_players } => {
            return host.discard_hands_execute_shuffle(state, catalog, entry, path, *all_players);
        }
        Operation::DiscardHandsThenDraw {
            players,
            draw_offset,
        } => {
            return host.discard_hands_execute_then_draw(
                state,
                catalog,
                entry,
                path,
                players,
                *draw_offset,
            );
        }
        Operation::DiscardDrawUpTo {
            maximum,
            draw_offset,
        } => {
            return host.discard_draw_up_to_execute(state, catalog, entry, *maximum, *draw_offset);
        }
        Operation::InspectHandAndAct {
            target,
            visibility,
            chooser,
            action,
            predicate,
            optional_owner_play_tax,
        } => {
            let progress = host.private_selection_hand_inspection_begin(
                state,
                catalog,
                entry,
                path.clone(),
                *target,
                *visibility,
                *chooser,
                *action,
                predicate.as_ref(),
                *optional_owner_play_tax,
            )?;
            return adapt_hand_inspection_progress(host, state, catalog, entry, progress);
        }
        Operation::InspectTargetLibrary {
            target,
            count,
            mode,
            opponent_only,
        } => {
            let progress = host.private_selection_target_library_inspection_begin(
                state,
                catalog,
                entry,
                path.clone(),
                *target,
                *count,
                *mode,
                *opponent_only,
            )?;
            return adapt_target_library_inspection_progress(entry, progress);
        }
        Operation::SearchDepartedNameAcrossZones { .. } => {
            return host.search_departed_name_begin(state, catalog, entry, path);
        }
        Operation::SearchNamedLibraryOrGraveyard { name, optional } => {
            match host.search_named_begin(
                state,
                catalog,
                entry,
                path.clone(),
                name.clone(),
                *optional,
            )? {
                SearchNamedProgress::Complete => return Ok(completed(false)),
                SearchNamedProgress::Pending(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::SearchNamed { request },
                    ));
                }
            }
        }
        Operation::SearchTargetNamedLibrary {
            slot,
            name,
            optional,
        } => {
            match host.search_named_begin_target_library(
                state,
                catalog,
                entry,
                path.clone(),
                *slot,
                name.clone(),
                *optional,
            )? {
                SearchNamedProgress::Complete => return Ok(completed(false)),
                SearchNamedProgress::Pending(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::SearchNamed { request },
                    ));
                }
            }
        }
        Operation::Exploit => {
            return Ok(match host.exploit_exploitrequest_prepare(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Exploit { request }),
                None => completed(false),
            });
        }
        Operation::ChooseGraveyardCardToZone { spec } => {
            return host.choose_graveyard_return_start(state, catalog, entry, spec);
        }
        Operation::SpellAscend => {
            if catalog.schema_version() < 6 || entry.object.kind != StackKind::Spell {
                return Err(invalid_state("ascend needs an admitted resolving spell"));
            }
            let gained = host.designations_try_grant_citys_blessing(state, entry.object.controller, true)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(gained));
        }
        Operation::TemptWithTheRing => {
            let controller = entry.object.controller;
            let ring_state = host.state_take_ring_state(state, controller);
            let mut ring_state = ring_state.unwrap_or_default();
            let result = host.tempt_begin_with_ring_state(state, catalog, entry, &mut ring_state);
            host.state_set_ring_state(state, controller, ring_state);
            return Ok(match result? {
                TemptProgress::Complete(_) => completed(true),
                TemptProgress::Pending(request) => {
                    pending_effect(entry, PendingInstruction::RingBearerChoice { request })
                }
            });
        }
        Operation::VentureIntoDungeon => {
            let actor = entry.object.controller;
            if !host.venture_limits_can_venture(state, catalog, actor)? {
                return Ok(completed(false));
            }
            return Ok(match host.dungeon_rooms_begin(catalog, state, actor)? {
                VentureProgress::Complete => completed(true),
                VentureProgress::Pending(request) => {
                    pending_effect(entry, PendingInstruction::VentureRoomChoice { request })
                }
            });
        }
        Operation::TakeInitiative => {
            let applied = host.events_initiative_take_on_resolution(state, catalog, entry, path)?;
            return Ok(completed(applied));
        }
        Operation::VentureIntoUndercity => {
            let actor = host.events_initiative_beneficiary(state, catalog, entry)?;
            if !state.player(actor)?.in_game || !host.venture_limits_can_venture(state, catalog, actor)? {
                return Ok(completed(false));
            }
            let authority = host.events_initiative_venture_cause(state, catalog, entry)?;
            return Ok(match host.dungeon_rooms_begin_with_mode(
                catalog, state, actor, VentureMode::Undercity, Some(authority),
            )? {
                VentureProgress::Complete => completed(true),
                VentureProgress::Pending(request) =>
                    pending_effect(entry, PendingInstruction::VentureRoomChoice { request }),
            });
        }
        Operation::CumulativeUpkeepUnits { cost } => {
            return host.cumulative_upkeep_units_begin(state, catalog, entry, *cost);
        }
        Operation::CumulativeUpkeepAddMana {color} => {
            return host.cumulative_upkeep_begin_add_mana(state,catalog,entry,*color);
        }
        Operation::CumulativeUpkeepLife { life_per_counter } => {
            return host.cumulative_upkeep_begin_life(state, catalog, entry, path, *life_per_counter);
        }
        Operation::CumulativeUpkeepObjects { cost_per_counter } => {
            return host.cumulative_upkeep_begin_objects(state, catalog, entry, path, cost_per_counter);
        }
        Operation::CumulativeUpkeepHybrid { colors } => {
            return host.cumulative_upkeep_begin_hybrid(state, catalog, entry, *colors);
        }
        Operation::CumulativeUpkeep { cost_per_counter } => {
            return host.cumulative_upkeep_begin(state, catalog, entry, cost_per_counter);
        }
        Operation::UntapControlledCreaturesOnAttack => {
            let np_rules_state_data::events::occurrences::TriggerContext::Delayed { event } = entry.trigger_context else {
                return Err(invalid_state("attack untap lacks its registered delayed occurrence"));
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
                || !matches!(host.events_event_at(state, event).map(|row| &row.kind),
                    Some(EventKind::DelayedTriggerFired {
                        clock: np_rules_state_data::effects::delayed::DelayClock::SameTurnAttack { turn, attacker },
                        controller, boundary: Some(_), ..
                    }) if *controller == entry.object.controller && attacker == controller
                        && *turn == state.turn_sequence())
            {
                return Err(invalid_state("attack untap differs from its bound declaration"));
            }
            let mut tapped = Vec::new();
            for card in state.battlefield().filter(|card| card.tapped && !card.phased_out) {
                if host.layers_current_characteristics(state, catalog, card.reference())?.is_some_and(|facts|
                    facts.controller == entry.object.controller && facts.has_type(CardType::Creature))
                {
                    tapped.push(card.reference());
                }
            }
            if tapped.is_empty() { return Ok(completed(false)); }
            let emitted = host.events_commit_ordinary_taps(state, catalog, &tapped, false,
                np_rules_state_data::events::tap::CommittedTapCause::Effect).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!emitted.is_empty()));
        }
        Operation::ScheduleDelayedTrigger {
            timing,
            ability_id,
            bind_source,
            object_binding,
        } => {
            if host.spell_gift_skip_return(state, catalog, entry, *timing)? {
                return Ok(completed(false));
            }
            return Ok(completed(
                host.delayed_schedule_execute_schedule_delayed_trigger(
                    state,
                    catalog,
                    entry,
                    *timing,
                    ability_id,
                    *bind_source,
                    *object_binding,
                )?,
            ));
        }
        Operation::ApplyDelayedReferredObject {
            action: np_card_program::artifacts::instruction::DelayedFixedObjectAction::ReturnDeathArrivalToOwnerHand
                | np_card_program::artifacts::instruction::DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield
                | np_card_program::artifacts::instruction::DelayedFixedObjectAction::ReturnWhileSourcePresent
                | np_card_program::artifacts::instruction::DelayedFixedObjectAction::ReturnSacrificeArrivalToOwnerBattlefield
                | np_card_program::artifacts::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
        } => return start_zone_change(host, state, catalog, entry, operation, None, path),
        Operation::ApplyDelayedReferredObject { .. }
            if host.delayed_schedule_is_reanimation_departure(catalog, entry) =>
        {
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::ApplyDelayedReferredObject { action } => {
            return Ok(completed(
                host.delayed_schedule_execute_delayed_referred_object_action(
                    state,
                    catalog,
                    entry,
                    *action,
                    path,
                )?,
            ));
        }
        Operation::CounterStackFollowup {
            guard,
            follow_if_uncounterable,
            target,
            body,
            destination,
        } => {
            let dest = match destination {
                np_card_program::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    CounterDestination::Graveyard
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::Exile => {
                    CounterDestination::Exile
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    CounterDestination::OwnerHand
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    CounterDestination::OwnerLibraryTop
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    CounterDestination::OwnerLibraryBottom
                }
            };
            return host.counter_followup_execute_with_options(
                state,
                catalog,
                entry,
                usize::from(*target),
                body,
                path,
                dest,
                *guard,
                if *follow_if_uncounterable {
                    CounterFollowupPolicy::AlwaysIfTargeted
                } else {
                    CounterFollowupPolicy::OnlyIfCountered
                },
            );
        }
        Operation::GainControl {
            target,
            duration,
            source_bound,
        } => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = host.gain_control_apply_gain_control(
                state,
                &mut journal,
                entry,
                *target,
                *duration,
                *source_bound,
                None,
            );
            state.control_effects = journal;
            return Ok(completed(result?));
        }
        Operation::GiveControl {
            target: np_card_program::artifacts::instruction::ControlTarget::Source,
            recipient: RecipientRef::UniquePlayerMaximum { metric },
            duration: np_card_program::layer_spec::Duration::ZoneObject,
        } => {
            return Ok(completed(host.gain_control_give_source_to_unique_maximum(
                state, catalog, entry, metric,
            )?));
        }
        Operation::GiveControl {
            target,
            recipient,
            duration,
        } => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = host.gain_control_apply_give_control(
                state,
                catalog,
                &mut journal,
                entry,
                *target,
                recipient,
                *duration,
            );
            state.control_effects = journal;
            return Ok(completed(result?));
        }
        Operation::GiveOtherControlledPermanents => {
            return host.gain_control_set_give_other_controlled_permanents(state, catalog, entry);
        }
        Operation::RestoreCreatureControlToOwners => {
            return host.gain_control_set_restore_to_owners(state, catalog, entry, Some(CardType::Creature), false);
        }
        Operation::RestorePermanentControlToOwners => {
            return host.gain_control_set_restore_to_owners(state, catalog, entry, None, false);
        }
        Operation::RestoreNontokenPermanentControlToOwners => {
            return host.gain_control_set_restore_to_owners(state, catalog, entry, None, true);
        }
        Operation::GainControlAnnouncedPermanents => {
            let ability = resolution_ability(host, catalog, entry)?
                .ok_or_else(|| invalid_state("paid control has no authored spell"))?;
            return host.gain_control_set_execute_paid_x_control(state, catalog, entry, &ability.target_groups);
        }
        Operation::GainControlAnnouncedCreatures => {
            let ability = resolution_ability(host, catalog, entry)?
                .ok_or_else(|| invalid_state("announced control has no authored group"))?;
            if matches!(ability.instructions.as_slice(),
                [Operation::GainControlAnnouncedCreatures, Operation::CreateAttachedRoleToken { target: 1, .. }])
            {
                return host.gain_control_set_execute_role_control(state, catalog, entry, &ability.target_groups);
            }
            return host.gain_control_set_execute_announced(state, catalog, entry, &ability.target_groups);
        }
        Operation::GainControlSet {
            predicate,
            duration,
            untap,
            haste,
            untap_before_control,
        } => {
            return host.gain_control_set_execute(
                state,
                catalog,
                entry,
                predicate,
                *duration,
                *untap,
                *haste,
                *untap_before_control,
            );
        }
        Operation::ExchangePermanentControl { left, right } => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = host.gain_control_apply_exchange_permanent_control(
                state,
                &mut journal,
                entry,
                *left,
                *right,
            );
            state.control_effects = journal;
            return Ok(completed(result?));
        }
        Operation::AddMana {
            color,
            amount,
            retain_until,
            spend_restriction,
            recipient,
        } => {
            let mana_recipient = match recipient {
                None | Some(RecipientRef::Controller) => ManaRecipient::Controller,
                Some(RecipientRef::ContextPlayer) => ManaRecipient::ContextPlayer,
                Some(_) => {
                    return Err(invalid_state(
                        "add_mana recipient must be controller or context_player",
                    ));
                }
            };
            return host.mana_op_execute_for_recipient(
                state,
                catalog,
                entry,
                *color,
                amount,
                *retain_until,
                spend_restriction.clone(),
                mana_recipient,
            )
            .map(|outcome| completed(outcome.is_some()));
        }
        Operation::PublicLibraryPiles { .. } => {
            return host.library_piles_begin(state, catalog, entry, path);
        }
        Operation::DrawTargetOpponentHandSurplus =>
            return host.choose_option_draw_target_opponent_hand_surplus(state, catalog, entry),
        Operation::ChoosePublicObject { choice: np_card_program::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy }
            if let Some(progress) = host.public_object_choice_force_sole_least(state, catalog, entry, operation, path)? =>
        {
            return Ok(progress);
        }
        Operation::ReanimateAfterMill | Operation::BounceForPowerCounters | Operation::ReanimateAttacking | Operation::DrawOpponentHandSurplus
        | Operation::OfferLifeToCounterCast { .. } | Operation::SpareBeforeDestruction { .. }
        | Operation::ChooseControlRecipient { .. } |
        Operation::ChoosePublicObject { .. }
        | Operation::CollectiveSourceDamage { .. } | Operation::ChooseOption { .. } => {
            if host.public_object_choice_is_land_return_or_discard(operation)
                && host.public_object_choice_slot(state, catalog, entry,
                    np_card_program::artifacts::instruction::PublicObjectChoice::ControlledLandToHand)?.is_none()
            {
                let child = host.path_enter_branch(operation, path,
                    np_card_program::artifacts::instruction_path::InstructionBranch::OptionBranch { index:0 })?
                    .ok_or_else(|| invalid_state("Land return lost its required discard alternative"))?;
                return execute_v4_path(host, state, catalog, entry, child);
            }
            if catalog.schema_version() < 6 {
                return Err(invalid_state("choose_option requires artifact schema 6"));
            }
            return Ok(
                match host.choose_option_chooseoptionrequest_prepare(
                    state,
                    catalog,
                    entry,
                    path.clone(),
                )? {
                    Some(request) => {
                        pending_effect(entry, PendingInstruction::ChooseOption { request })
                    }
                    None if matches!(operation, Operation::ChoosePublicObject {
                        choice: np_card_program::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
                    }) => host.lone_blocker_commit(state, catalog, entry, None)?,
                    None => completed(false),
                },
            );
        }
        Operation::PreventCombatDamageFromTargetPlayersCreatures => {
            return Ok(completed(host.prevention_apply_target_players_creature_combat(
                state, entry,
            )?));
        }
        Operation::CreateDamagePreventionShield {
            subject,
            mode,
            damage_kind,
            application_group,
            scope,
            aftermath,
        } => {
            return Ok(completed(host.prevention_apply(
                state,
                catalog,
                entry,
                subject,
                mode,
                *damage_kind,
                application_group.as_deref(),
                scope.as_ref(),
                aftermath.as_ref(),
            )?));
        }
        Operation::CreateDamageRedirection {
            scope,
            destination,
            maximum_damage,
            consume_on_application,
        } => {
            return Ok(completed(host.prevention_apply_redirection(
                state,
                catalog,
                entry,
                *scope,
                *destination,
                *maximum_damage,
                *consume_on_application,
            )?));
        }
        Operation::ChooseTurnMana { amount } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            return host.choose_mana_begin(state, catalog, entry, count, false, [true; 5]);
        }
        Operation::OfferManaForOpponentsIslands => {
            return Ok(match host.choose_mana_optional_islands_request(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::ChooseMana { request }),
                None => completed(false),
            });
        }
        Operation::ChooseManaAmount { amount, combination, colors, .. } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            return host.choose_mana_begin(state, catalog, entry, count, *combination, *colors);
        }
        Operation::ChooseMana {
            amount,
            combination,
            colors,
        } => {
            return host.choose_mana_begin(state, catalog, entry, *amount, *combination, *colors);
        }
        Operation::DoubleControllerCounters => {
            return host.proliferate_double_controller_counters(state, entry);
        }
        Operation::IncrementTargetCounterKinds { .. } => {
            let target = target.ok_or_else(|| invalid_state("counter-kind increment lost its announced target"))?;
            return host.proliferate_increment_target_counter_kinds(state, catalog, entry, target);
        }
        Operation::AdjustTargetTimeCountersWithX { add } => {
            let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, 0)? else {
                return Ok(completed(false));
            };
            let amount = host.bindings_paid_announced_x(state, catalog, entry)?;
            if amount == 0 { return Ok(completed(false)); }
            return Ok(completed(commit_counter_legs(host, state, catalog, entry, vec![ResolvedCounterLeg {
                object: subject, counter: CounterKind::Time, amount, cause: cause(entry),
                direction: if *add { CounterDirection::Place } else { CounterDirection::Remove },
            }])?));
        }
        Operation::AdjustTimeCountersAcrossZones { add, amount } => {
            return host.time_travel_adjust_all(state, catalog, entry, *add, *amount);
        }
        Operation::TimeTravel => {
            return Ok(match host.time_travel_timetravelchoice_prepare(state, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::TimeTravel { request }),
                None => completed(false),
            });
        }
        Operation::ReflexiveOwnDeathPowerDamage { .. } => {
            let proposals = host.death_combat_own_death_damage_proposals(state, catalog, entry)?;
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = host.events_prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry, error))?;
            return finish_damage(host, state, catalog, entry, progress);
        }
        Operation::ProliferateForCreatureArrivals => {
            if host.proliferate_remaining_for_creature_arrivals(state, catalog, entry)?.1 == 0 {
                return Ok(completed(false));
            }
            return Ok(match host.proliferate_proliferatechoice_prepare(state, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Proliferate { request }),
                None => completed(false),
            });
        }
        Operation::Proliferate | Operation::ProliferateThenPhaseOut => {
            return Ok(match host.proliferate_proliferatechoice_prepare(state, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Proliferate { request }),
                None => completed(false),
            });
        }
        Operation::UntapControlledCreaturesAfterDungeon => {
            return host.dungeon_untap_resolve(state, catalog, entry);
        }
        Operation::ChooseUntapLands {
            maximum,
            controller_scope,
        } => {
            return Ok(
                match host.choose_untap_lands_chooseuntaplandschoice_prepare(
                    state,
                    catalog,
                    entry,
                    *maximum,
                    *controller_scope,
                )? {
                    Some(request) => {
                        pending_effect(entry, PendingInstruction::ChooseUntapLands { request })
                    }
                    None => completed(false),
                },
            );
        }
        Operation::RevealColoredHandThenEffect { color, followup } => {
            return match host.reveal_colored_hand_revealcoloredhandchoice_prepare_or_resolve(
                state,
                catalog,
                entry,
                *color,
                followup.clone(),
            )? {
                Some(request) => {
                    Ok(pending_effect(entry, PendingInstruction::RevealColoredHand { request }))
                }
                None => host.reveal_colored_hand_execute_followup(
                    state,
                    catalog,
                    entry,
                    entry.object.controller,
                    followup,
                    0,
                ),
            };
        }
        Operation::ReceivedCombatLife { controller_gains } => {
            return host.player_hit_resolve_received_combat_life(state,catalog,entry,*controller_gains);
        }
        Operation::DrawForSourceDeathCounter { counter } => {
            let count = source_death_counter_amount(host, state, entry, *counter)?;
            return host.draws_start(state, catalog, entry, entry.object.controller, count);
        }
        Operation::LoseLifeForSourceDeathCounter { counter } => {
            let amount = source_death_counter_amount(host, state, entry, *counter)?;
            let lost = host.events_lose_life(state, catalog, entry.object.controller, amount, None, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(lost.is_some()));
        }
        Operation::GrantUnlimitedHandSizeForGame => {
            let player = entry.object.controller;
            if !state.player(player)?.in_game {return Ok(completed(false));}
            let timestamp = StateMoreExt::next_timestamp(state);
            let parent=cause(entry).or_else(|| entry.is_copy.then(||
                host.events_journal(state).iter().rev().find(|row| matches!(row.kind,
                    EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::StackAdded {stack,..}) if stack==entry.id
                )).map(|row|row.id)).flatten())
                .ok_or_else(||invalid_state("hand-size grant lost its resolving source"))?;
            host.events_emit_caused(state,parent,EventKind::UnlimitedHandSizeGranted {player,timestamp})
                .map_err(|error|effect_error(entry,error))?;
            return Ok(completed(true));
        }
        Operation::DrawBySelfCombatD20 => return host.token_die_start_draw(state,catalog,entry),
        Operation::DrawAmount { amount } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            return host.draws_start(state, catalog, entry, entry.object.controller, count);
        }
        Operation::DrawEachPlayerAmount { amount } => {
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            for seat in host.scheduler_apnap_order(state) {
                let progress = host.draws_start(state, catalog, entry, seat, count)?;
                if !matches!(progress, EffectProgress::Complete(_)) {
                    return Ok(progress);
                }
            }
            return Ok(completed(true));
        }
        Operation::ReanimateDepartedPermanent | Operation::DeathReturnWithCounter { .. } => {
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::Amass { amount, subtype } => {
            return host.tokens_amass(state, catalog, entry, amount, subtype, path);
        }
        Operation::Populate | Operation::PopulateWithHasteAndCleanup => {
            return host.tokens_populate(state, catalog, entry, operation, path);
        }
        Operation::CreateTokensForPlayerTotals { token, measure } => {
            let count = host.tokens_player_total_count(state,entry.object.controller,*measure)?;
            return create_token_for(host, state,catalog,entry,token,count,None,false,false,None);
        }
        Operation::CreateDeclaredAttackerToken { token, attacking } => {
            return host.tokens_declared_attack_execute(state, catalog, entry, token, *attacking);
        }
        Operation::CreateAttackingOpponentToken { token } => {
            if entry.is_copy && catalog.token(token).is_some_and(|card| card.subtypes == ["gold"]) {
                return Err(invalid_state("predefined attack token requires its original trigger"));
            }
            let owner = host.events_occurrences_attacking_opponent_for_token(
                state, catalog, entry.object.controller, entry.trigger_context,
            ).map_err(|error| effect_error(entry, error))?;
            let Some(owner) = owner else { return Ok(completed(false)) };
            let created = host.tokens_create_with_flags(
                state, catalog, entry, token, owner, 1, false, false, None, false,
            )?;
            return Ok(completed(!created.is_empty()));
        }
        Operation::CreateTokenBySourceCounterThreshold { token, counter, minimum } => {
            return host.tokens_create_by_source_counter_threshold(state, catalog, entry, token, *counter, *minimum);
        }
        Operation::CreateTokenIfCastSpellAllColors { token } => {
            if !committed_cast_has_all_colors(host, state, entry)? {
                return Ok(completed(false));
            }
            return Ok(completed(!host.tokens_create_with_flags(
                state, catalog, entry, token, entry.object.controller, 1, false, false, None, false,
            )?.is_empty()));
        }
        Operation::CreateTokensForDepartureCounters { token } => {
            let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("counter token creation requires a departure event"));
            };
            if entry.object.kind != StackKind::TriggeredAbility
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("counter token creation lost its trigger receipt"));
            }
            let receipt = host.events_departure(state, subject)
                .filter(|receipt| receipt.before.origin == Zone::Battlefield && (
                    receipt.event == event || (receipt.destination == Zone::Outside
                        && matches!(receipt.cause, np_rules_state_data::events::departures::DepartureCause::EliminatedOwner { .. })
                        && host.events_event_at(state, event).is_some_and(|row|
                            row.cause == Some(receipt.event) && matches!(&row.kind,
                                EventKind::ZoneChanged {
                                    from: Some(prior), origin: Zone::Battlefield, destination: Zone::Outside, ..
                                } if *prior == subject)))
                ))
                .ok_or_else(|| invalid_state("counter token creation lost its departure receipt"))?;
            let count = receipt.counters_before()
                .and_then(|counters| counters.get(CounterKind::PlusOnePlusOne.name()))
                .copied().filter(|&n| n > 0)
                .ok_or_else(|| invalid_state("counter token creation lost its +1/+1 count"))?;
            return create_token_for(host, state, catalog, entry, token, count, None, false, false, None);
        }
        Operation::CreatePromisedToken { token } => {
            if entry.object.kind == StackKind::Spell {
                return host.spell_gift_deliver(state, catalog, entry, token);
            }
            let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("promised token lacks its entry occurrence"));
            };
            if entry.object.source != Some(subject)
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("promised token changed the entering object"));
            }
            let Some(EventKind::ZoneChanged {
                to: Some(entered), origin: Zone::Stack, destination: Zone::Battlefield,
                details: Some(details), ..
            }) = host.events_event_at(state, event).map(|row| &row.kind) else {
                return Err(invalid_state("promised token lost its committed entry"));
            };
            let Some((_, seat)) = details.promised_gift.filter(|_| *entered == subject) else {
                return Err(invalid_state("promised token lacks the selected opponent"));
            };
            if !state.player(seat).map_err(invalid_state)?.in_game {
                return Ok(completed(false));
            }
            return Ok(completed(!host.tokens_create(state, catalog, entry, token, seat, 1, false)?.is_empty()));
        }
        Operation::InvestigateSequential { clue_token, count } => {
            return host.tokens_investigate_sequential(state, catalog, entry, clue_token, count);
        }
        operation @ (Operation::Monstrosity { .. } | Operation::MonstrosityFromControlledCreatureCounters) => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            // CR 701.31a: if this permanent is already monstrous, nothing happens.
            if state.is_monstrous(source) {
                return Ok(completed(false));
            }
            let amount = match operation {
                Operation::Monstrosity { amount } => *amount,
                _ => host.counter_placement_controlled_creature_counter_total(state, catalog, entry)?,
            };
            if amount > 0 {
                place_counters(host, state, catalog, entry, source, CounterKind::PlusOnePlusOne, amount)?;
            }
            host.state_commit_permanent_status_change(state, 
                    source,
                    PermanentStatusChange::BecomeMonstrous(amount),
                )
                .map_err(|error| effect_error(entry, error))?;
            host.events_publish_became_monstrous(state, catalog, source, amount)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::Renown { amount } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            // CR 702.112a: if this permanent is already renowned, nothing happens.
            if state.is_renowned(source) {
                return Ok(completed(false));
            }
            if *amount > 0 {
                place_counters(host, state, catalog, entry, source, CounterKind::PlusOnePlusOne, *amount)?;
            }
            host.state_commit_permanent_status_change(state, 
                    source,
                    PermanentStatusChange::BecomeRenowned,
                )
                .map_err(|error| effect_error(entry, error))?;
            host.events_publish_renown(state, catalog, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::BecomeSaddled => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            // CR 702.171a / 702.171b: permanent becomes saddled until end of turn.
            host.state_commit_permanent_status_change(state, 
                    source,
                    PermanentStatusChange::BecomeSaddled,
                )
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::PhaseOutEquippedCreature => {
            let (_, captured) = host.events_occurrences_equipped_phasing_activation(state, entry)
                .ok_or_else(|| invalid_state("equipped phasing lacks its sealed attachment snapshot"))?;
            let source = entry.object.source.ok_or_else(|| invalid_state("equipped phasing lost its source"))?;
            let subject = if state.object(source).is_ok() {
                if !host.layers_current_characteristics(state, catalog, source)?
                    .is_some_and(|facts| facts.zone == Zone::Battlefield
                        && facts.subtypes.iter().any(|kind| kind.eq_ignore_ascii_case("equipment")))
                {
                    return Ok(completed(false));
                }
                host.attached_permanent_resolve_attached_permanent(
                    state, catalog, source, &[CardType::Creature], None,
                )?
            } else {
                match captured {
                    Some(object) if state.object(object)
                        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                        && host.layers_current_characteristics(state, catalog, object)?
                            .is_some_and(|facts| facts.has_type(CardType::Creature)) => Some(object),
                    _ => None,
                }
            };
            let Some(object) = subject else { return Ok(completed(false)); };
            let event = host.events_commit_effect_phase_out(state, catalog, entry, &[object], np_rules_state_data::layers::PhaseReturn::Untap)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::PhaseOutTargetWhileSourceControlled => {
            let Some(object) = host.bindings_legal_target_object(state, catalog, entry, 0)? else {
                return Ok(completed(false));
            };
            let source = entry.object.source.ok_or_else(|| invalid_state("Saga phasing lost its source"))?;
            let phase_anchor = if let Some(occurrence) = entry.trigger_occurrence {
                if !host.events_event_at(state, occurrence.cause).is_some_and(|event| matches!(
                    &event.kind, EventKind::CounterPlaced { subject, counter, .. }
                    if *subject == source && counter == "lore"
                )) {
                    return Err(invalid_state("Saga phasing lacks its verified source lore event"));
                }
                occurrence.cause
            } else {
                host.events_occurrences_copied_phase_trigger_event(state, entry)
                    .ok_or_else(|| invalid_state("Saga phasing lacks its chapter occurrence or copy announcement"))?
            };
            let controller = entry.object.controller;
            let source_control_continued = host.bindings_live_battlefield_source(state, entry) == Some(source)
                && state.object(source).is_ok_and(|card| card.controller == controller)
                && !host.events_journal(state).iter().rev().take_while(|event| event.id.0 > phase_anchor.0)
                    .any(|event| match &event.kind {
                        EventKind::ControlChanged { permanent, .. } => *permanent == source,
                        EventKind::PermanentPhased { phased_out, .. } => phased_out.contains(&source),
                        _ => false,
                    });
            let duration = if source_control_continued {
                let continuity = host.state_start_source_continuity(state, source).map_err(|error| effect_error(entry, error))?;
                np_rules_state_data::layers::PhaseReturn::WhileSourceControlled { source, controller, continuity }
            } else {
                np_rules_state_data::layers::PhaseReturn::Untap
            };
            let event = host.events_commit_effect_phase_out(state, catalog, entry, &[object], duration)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::UntapAndHoldCreaturesWithTimeCounters => {
            let mut creatures = Vec::new();
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let object = card.reference();
                if host.layers_current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
                {
                    creatures.push(object);
                }
            }
            let prior_events = host.events_journal(state).len();
            host.events_commit_ordinary_taps(
                state, catalog, &creatures, false, np_rules_state_data::events::tap::CommittedTapCause::Effect,
            ).map_err(|error| effect_error(entry, error))?;
            let Some(source) = entry.object.source.filter(|&object| {
                state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield)
            }) else {
                return Ok(completed(host.events_journal(state).len() != prior_events));
            };
            let Some(phase_event) = host.events_commit_effect_phase_out(
                state, catalog, entry, &creatures,
                np_rules_state_data::layers::PhaseReturn::UntilSourceLeaves { source, tapped: false },
            ).map_err(|error| effect_error(entry, error))? else {
                return Ok(completed(host.events_journal(state).len() != prior_events));
            };
            let Some(EventKind::PermanentPhased { phased_out, .. }) =
                host.events_event_at(state, phase_event).map(|event| &event.kind)
            else {
                return Err(invalid_state("counted creature phasing lost its committed event"));
            };
            let counted = creatures.iter().filter(|object| phased_out.contains(object)).count();
            let count = u32::try_from(counted).map_err(|_| invalid_state("creature phase count exceeds counter bounds"))?;
            if count != 0 && host.bindings_live_battlefield_source(state, entry) == Some(source) {
                place_counters(host, state, catalog, entry, source, CounterKind::Time, count)?;
            }
            return Ok(completed(true));
        }
        Operation::PhaseOutControlledLands => {
            let mut roots = Vec::new();
            for card in state.battlefield().filter(|card| {
                card.controller == entry.object.controller && !card.phased_out
            }) {
                let object = card.reference();
                if host.layers_current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.has_type(CardType::Land))
                {
                    roots.push(object);
                }
            }
            let event = host.events_commit_effect_phase_out(
                state, catalog, entry, &roots, np_rules_state_data::layers::PhaseReturn::Untap,
            ).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::PhaseOutTargets {} => {
            if single_declared_target_group_len(host, entry)? != Some(entry.object.targets.len()) {
                return Err(invalid_state("phase-out lost its declared target group"));
            }
            let domains = instruction_target_bindings(host, catalog, resolution_ability(host, catalog, entry)?, entry)?;
            let context = host.bindings_target_context(entry);
            let mut roots = Vec::new();
            for (requirement, target) in domains.into_iter().zip(&entry.object.targets) {
                if host.actions_target_is_legal(state, catalog, context, requirement, target)? {
                    roots.push(object_operand(Some(*target))?);
                }
            }
            if roots.is_empty() {
                return Ok(completed(false));
            }
            let event = host.events_commit_effect_phase_out(
                state, catalog, entry, &roots, np_rules_state_data::layers::PhaseReturn::Untap,
            ).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::PhaseOutPermanent { target } => {
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let object = object_operand(Some(bound))?;
            if !state
                .object(object)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let event = host.events_commit_effect_phase_out(
                state,
                catalog,
                entry,
                &[object],
                np_rules_state_data::layers::PhaseReturn::Untap,
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::LoseLifeForTargetSpellManaValue => {
            let Some(Target::Stack { stack }) = target else { return Ok(completed(false)); };
            let Some(spell) = host.scheduler_stack(state).iter().find(|s| s.id == stack && s.object.kind == StackKind::Spell)
                else { return Ok(completed(false)); };
            let source = spell.object.source.ok_or_else(|| invalid_state("Target spell lacks a source"))?;
            let base = host.layers_current_characteristics(state, catalog, source)?
                .and_then(|facts| facts.mana_value)
                .ok_or_else(|| invalid_state("Target spell lacks a mana value"))?;
            let x = spell.paid_cost.as_ref().and_then(|paid| paid.declaration.announced_x).unwrap_or(0);
            let extra = spell.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .and_then(|a| a.costs.as_ref()).and_then(|c| c.extended_mana.as_ref())
                .map(|cost| cost.checked_total_x_mana(x)).transpose()?.unwrap_or(0);
            let amount = base.checked_add(extra).ok_or_else(|| invalid_state("Stack mana value overflow"))?;
            let event = host.events_lose_life(state, catalog, entry.object.controller, amount, None, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::CounterOpponentsStackAbilities => {
            return Ok(completed(host.scheduler_counter_opponents_stack_abilities(state, catalog, entry)?));
        }
        Operation::ExileAnnouncedSpells | Operation::ExileOtherSpellsThenCounterAbilities => {
            return Ok(completed(host.scheduler_exile_stack_spells(state, catalog, entry, operation)?));
        }
        Operation::RedirectStackTargetToSource { optional } => {
            let Some(Target::Stack { stack }) = host.bindings_current_bound_target(state, entry, 0)? else {
                return Ok(completed(false));
            };
            let Some(request) = host.copy_retarget_copyretargetrequest_prepare_source_redirect(
                state, catalog, entry, stack, *optional,
            )? else { return Ok(completed(false)); };
            return Ok(pending_effect(entry, PendingInstruction::CopyRetarget { request }));
        }
        Operation::ChooseNewStackTargets => {
            let Some(Target::Stack { stack }) = host.bindings_current_bound_target(state, entry, 0)? else {
                return Ok(completed(false));
            };
            let Some(request) = host.copy_retarget_copyretargetrequest_prepare_original(
                state, catalog, entry, stack,
            )? else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(entry, PendingInstruction::CopyRetarget { request }));
        }
        Operation::ChangeSingleSpellTarget | Operation::ChangeSingleStackTarget => {
            let Some(Target::Stack { stack }) = target else {
                return Ok(completed(false));
            };
            let Some(request) = host.copy_retarget_copyretargetrequest_mandatory(
                state, catalog, entry, stack, matches!(operation, Operation::ChangeSingleStackTarget),
            )? else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(entry, PendingInstruction::CopyRetarget { request }));
        }
        Operation::CopyStackItem {
            source,
            target_mode,
        } => {
            let Some(original_id) = host.copy_retarget_original_for_copy(state, entry, source)? else {
                return Ok(completed(false));
            };
            let Some(has_targets) = host.scheduler_stack(state)
                .iter()
                .find(|e| e.id == original_id)
                .map(|e| !e.object.targets.is_empty())
            else {
                return Ok(completed(false));
            };
            if *target_mode == StackCopyTargetMode::Retarget
                && has_targets
                && let Some(request) =
                    host.copy_retarget_copyretargetrequest_prepare(state, catalog, entry, original_id)?
            {
                return Ok(pending_effect(
                    entry,
                    PendingInstruction::CopyRetarget { request },
                ));
            }
            let copied = host.scheduler_copy_stack_item_during_resolution(
                catalog, state, entry, original_id, None,
            )?;
            return Ok(completed(copied.is_some()));
        }
        Operation::GoadCreatures { scope } => {
            return host.goad_execute_creature_set(state, catalog, entry, *scope);
        }
        Operation::GoadAttackTargets => {
            let count = single_declared_target_group_len(host, entry)?
                .ok_or_else(||invalid_state("goad requires one declared attack group"))?;
            let mut subjects = Vec::new();
            for index in 0..count {
                if let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, index)? {
                    subjects.push(subject);
                }
            }
            let result = host.goad_execute_goad_many(state,catalog,entry,&subjects,false)?;
            return Ok(completed(!result.goaded.is_empty()));
        }
        Operation::Goad {
            target,
            rest_of_game,
        } => {
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            return host.goad_execute_goad(
                state,
                catalog,
                entry,
                permanent,
                *rest_of_game,
            );
        }
        Operation::DetainOpponentsNonlands { maximum_mana_value } => {
            return host.goad_detain_opposing_nonlands(state, catalog, entry, *maximum_mana_value);
        }
        Operation::Detain { target } => {
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let detainer = entry.object.controller;
            let player = state
                .player(detainer)
                .map_err(|error| effect_error(entry, error))?;
            if !player.in_game {
                return Ok(completed(false));
            }
            let expires_at_turn = player
                .turns_begun
                .checked_add(1)
                .ok_or_else(|| invalid_state("detain expiration turn"))?;
            let created = cause(entry);
            if state.detain_designations.iter().any(|existing| {
                existing.permanent == permanent
                    && existing.detainer == detainer
                    && existing.expires_at_turn == expires_at_turn
            }) {
                return Ok(completed(true));
            }
            state
                .detain_designations
                .push(np_rules_state_data::effects::goad::DetainDesignation {
                    permanent,
                    detainer,
                    expires_at_turn,
                    created,
                });
            return Ok(completed(true));
        }
        Operation::Suspect { target } => {
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            host.state_set_suspected(state, permanent, true)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::Discover { amount, .. } => {
            return host.discover_execute_discover(state, catalog, entry, amount, path);
        }
        Operation::ReturnOwnCommanderToHand => {
            return host.own_commander_execute_return_own_commander_to_hand(
                state, catalog, entry, path,
            );
        }
        Operation::DrawAndLoseLifeByOwnedCommanderManaValue => {
            return host.own_commander_execute_owned_commander_mv_draw_lose_life(
                state, catalog, entry, path,
            );
        }
        Operation::ManifestTopWithCounters { amount } => {
            let actor = entry.object.controller;
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            let Some(result) = host.manifest_execute_manifest_top(state, catalog, actor, actor, cause(entry))?
                else { return Ok(completed(false)); };
            if count > 0 {
                let prepared = host.events_prepare_resolved_counters_with_actor(
                    state, vec![ResolvedCounterLeg {
                        object: result.arrival,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: CounterDirection::Place,
                        amount: count,
                        cause: Some(result.manifest_event),
                    }], Some(actor),
                ).map_err(|error| effect_error(entry, error))?;
                host.events_commit_counters_with_catalog(state, catalog, prepared)
                    .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(true));
        }
        Operation::ManifestTopTwo | Operation::CloakTop => {
            use np_rules_state_data::state::FaceDownForm;
            let actor = entry.object.controller;
            let (count,form) = if matches!(operation,Operation::ManifestTopTwo) {
                (2,FaceDownForm::Manifest)
            } else { (1,FaceDownForm::Cloak) };
            let mut changed=false;
            for _ in 0..count {
                let Some(card) = state.top_of_library(actor) else { break };
                host.events_enter_face_down(state,catalog,actor,card,form,cause(entry))?;
                changed=true;
            }
            return Ok(completed(changed));
        }
        Operation::ManifestHand | Operation::CloakTopFiveChooseTwo => {
            let actor = entry.object.controller;
            let scope = if matches!(operation,Operation::ManifestHand) {
                PrivateZoneScope::Hand
            } else { PrivateZoneScope::LibraryTop { requested:5 } };
            let domain = host.state_inspect_private_domain(state, actor,actor,scope)?;
            if domain.subjects().is_empty() { return Ok(completed(false)); }
            if let PrivateZoneScope::LibraryTop { requested } = scope {
                host.state_begin_scry_knowledge(state, actor,requested,domain.subjects())?;
            }
            return Ok(pending_effect(entry,PendingInstruction::FaceDownChoice { actor,path:path.clone(),domain }));
        }
        Operation::ManifestTop => {
            let res = host.manifest_execute_manifest_top(
                state,
                catalog,
                entry.object.controller,
                entry.object.controller,
                cause(entry),
            )?;
            return Ok(completed(res.is_some()));
        }
        Operation::ManifestTopAttachSourceAsAura => {
            let changed = host.manifest_execute_manifest_top_attach_source_as_aura(
                state,
                catalog,
                entry.object.source,
                entry.object.controller,
                cause(entry),
            )?;
            return Ok(completed(changed));
        }
        Operation::ManifestForTargetController { dread: false } => {
            let Some(actor) = host.manifest_target_controller(state, catalog, entry)? else { return Ok(completed(false)); };
            let result = host.manifest_execute_manifest_top(state, catalog, actor, actor, cause(entry))?;
            return Ok(completed(result.is_some()));
        }
        Operation::ManifestDread | Operation::ManifestDreadAttachSource
        | Operation::ManifestDreadWithCounters { .. } | Operation::ManifestForTargetController { dread: true } => {
            let actor = if matches!(operation, Operation::ManifestForTargetController { .. }) {
                let Some(actor) = host.manifest_target_controller(state, catalog, entry)? else { return Ok(completed(false)); };
                actor
            } else { entry.object.controller };
            if !state.player(actor).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let domain = host.state_inspect_private_domain(state, 
                    actor,
                    actor,
                    PrivateZoneScope::LibraryTop { requested: 2 },
                )
                .map_err(|error| effect_error(entry, error))?;
            match domain.subjects().len() {
                0 => return Ok(completed(false)),
                1 => {
                    let res = host.manifest_execute_manifest_dread(
                        state, catalog, actor, &domain, domain.subjects().first().copied(), cause(entry),
                    )?.manifested;
                    if matches!(operation, Operation::ManifestDreadAttachSource)
                        && let Some(ref result) = res
                        && host.bindings_live_battlefield_source(state, entry).is_some()
                    {
                        host.modifiers_attach_source(state, catalog, entry, result.arrival)?;
                    }
                    if let (Operation::ManifestDreadWithCounters { count }, Some(result)) = (operation, &res) {
                        host.manifest_place_manifest_result_counters(state, catalog, actor, result.clone(), *count)?;
                    }
                    return Ok(completed(res.is_some()));
                }
                2 => {
                    host.state_begin_scry_knowledge(state, actor, 2, domain.subjects())
                        .map_err(|error| effect_error(entry, error))?;
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::ManifestDread {
                            actor,
                            path: path.clone(),
                            domain,
                        },
                    ));
                }
                _ => {
                    return Err(invalid_state(
                        "manifest dread top-2 library domain exceeded 2 cards",
                    ));
                }
            }
        }
        Operation::KinshipReveal { .. } => {
            return host.kinship_execute_kinship_reveal(
                state,
                catalog,
                entry,
                operation,
                path,
            );
        }
        Operation::Connive {
            card,
            player,
            count,
        } => {
            if *count == 0 {
                return Ok(completed(false));
            }
            let Some((permanent, actor)) = resolve_connive_operands(host, state, entry, card, player)?
            else {
                return Ok(completed(false));
            };
            let count = if *card == ConniveCardRef::EquippedCombatDealer {
                host.connive_equipped_subject(state, entry)?.1
            } else { *count };
            let op_cause = cause(entry);
            let mut drew_any = false;
            for _ in 0..count {
                let draft = match host.events_prepare_draw_one(state, catalog, actor, op_cause)
                    .map_err(|error| effect_error(entry, error))?
                {
                    DrawProgress::Prohibited => break,
                    DrawProgress::Empty => None,
                    DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
                    DrawProgress::Zone(ZoneProgress::Awaiting(_)) => {
                        return Err(invalid_state(
                            "connive draw requires a pending replacement choice",
                        ));
                    }
                };
                match host.events_commit_draw_one(
                    state,
                    catalog,
                    actor,
                    DrawMode::DuringPlay,
                    draft,
                )
                .map_err(|error| effect_error(entry, error))?
                {
                    DrawResult::Drawn { .. } => {
                        drew_any = true;
                    }
                    DrawResult::Prohibited | DrawResult::Empty => break,
                    DrawResult::Replaced { .. } | DrawResult::ExiledForTurn => {}
                }
            }
            let domain = host.state_inspect_private_domain(state, actor, actor, PrivateZoneScope::Hand)
                .map_err(|error| effect_error(entry, error))?;
            if domain.subjects().is_empty() {
                host.connive_publish(state, catalog, entry, permanent, actor)?;
                return Ok(completed(drew_any));
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::Connive {
                    actor,
                    permanent,
                    count,
                    path: path.clone(),
                    domain,
                },
            ));
        }
        Operation::PlaceSourceDepartureCounters { death_only, .. } => {
            return place_source_death_counters(host, state, catalog, entry, object_operand(target)?, *death_only);
        }
        Operation::OfferModularCounterTransfer { target } => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            let count = modular_source_plus_one_counters(host, state, source);
            if count == 0 {
                return Ok(completed(false));
            }
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let destination = object_operand(Some(bound))?;
            if !is_live_battlefield_artifact_creature(host, state, catalog, entry, destination)? {
                return Ok(completed(false));
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::ModularTransfer {
                    actor: entry.object.controller,
                    source,
                    target: *target,
                    count,
                },
            ));
        }
        Operation::OfferGraftCounterMovement => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            if !live_graft_source_has_plus_one_counter(state, source) {
                return Ok(completed(false));
            }
            let Some(destination) = resolve_live_event_object(host, 
                state,
                entry,
                EventObjectRef::EntryObject,
                "offer_graft_counter_movement",
            )?
            else {
                return Ok(completed(false));
            };
            if destination == source || !is_live_battlefield_object(state, destination) {
                return Ok(completed(false));
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::GraftTransfer {
                    actor: entry.object.controller,
                    source,
                    destination,
                },
            ));
        }
        Operation::ChooseMyriadTokenDestinations { .. } => {
            return host.tokens_execute_choose_myriad_token_destinations(state, catalog, entry);
        }
        Operation::EncoreTokens => {
            return host.tokens_encore_execute_encore_tokens(state, catalog, entry);
        }
        Operation::Extort => {
            let controller = entry.object.controller;
            if !state.player(controller).is_ok_and(|player| player.in_game) {
                return Ok(completed(false));
            }
            let price = ManaCost {
                generic: 1,
                colored: [0; 6],
            };
            let request = host.optional_prepare_optional_hybrid_wb_mana(entry, controller, &price)?;
            return Ok(pending_effect(entry, PendingInstruction::Extort { request }));
        }
        Operation::RecycleGraveyardsIntoLibraries {
            players,
            include_hand,
            include_source,
            nonland_only,
            return_owned_commanders,
            placement,
        } => {
            return host.zone_results_execute_recycle_graveyards_into_libraries(
                state,
                catalog,
                entry,
                players,
                *include_hand,
                *include_source,
                *nonland_only,
                *return_owned_commanders,
                *placement,
            );
        }
        Operation::ReturnRandomGraveyardCards {
            count,
            subject,
            subtype,
            creature_to_battlefield,
        } => {
            return host.return_random_gy_execute(
                state,
                catalog,
                entry,
                *count,
                *subject,
                subtype.as_deref(),
                *creature_to_battlefield,
            );
        }
        Operation::PrepareTarget { target } => {
            let Some(object) = host.bindings_legal_bound_object(state, catalog, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let changed = host.state_prepare_target_if_eligible(state, catalog, object)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::PrepareSource => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            if !state
                .object(source)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let changed = host.state_commit_prepared(state, catalog, source)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::GainClassLevel { level } => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            let Some(current) = state
                .object(source)
                .ok()
                .filter(|card| card.zone == Zone::Battlefield && !card.phased_out)
                .map(|card| host.state_permanent_class_level(state, card.reference()))
            else {
                return Ok(completed(false));
            };
            let current_level = current.unwrap_or(1);
            if current_level.checked_add(1) != Some(*level) {
                return Err(invalid_state(
                    "class level must advance by exactly 1 from current level",
                ));
            }
            host.state_commit_permanent_status_change(state, 
                    source,
                    PermanentStatusChange::SetClassLevel {
                        expected: current,
                        level: *level,
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            host.events_publish_class_level_changed(state, catalog, source, *level)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        // A singleton is a fixed setting. Do not issue a choice or priority window.
        Operation::SetTargetBasicLandType { basic, duration, .. } => {
            if matches!(duration, np_card_program::layer_spec::Duration::UntilSourceLeaves | np_card_program::layer_spec::Duration::UntilSourceBattlefieldExit) {
                let Some(source) = entry.object.source else { return Ok(completed(false)); };
                let target = object_operand(target)?;
                return Ok(completed(host.layers_set_basic_land_type_while_bound(
                    state, catalog, target, source, *basic, *duration == np_card_program::layer_spec::Duration::UntilSourceLeaves,
                )?));
            }
            return Ok(completed(host.layers_set_basic_land_type_for_duration(
                state,catalog,&[object_operand(target)?],*basic,*duration,
            )?));
        }
        Operation::ChooseBasicLandType {
            choices,
            targets: np_card_program::artifacts::instruction::BasicLandTypeTargetSet::Target0,
        } if choices.len() == 1 => {
            let Some(Target::Object { object }) = host.bindings_current_bound_target(state, entry, 0)? else {
                return Ok(completed(false));
            };
            if !host.layers_current_characteristics(state, catalog, object)?
                .is_some_and(|facts| facts.has_type(CardType::Land))
            {
                return Ok(completed(false));
            }
            return Ok(completed(host.layers_set_basic_land_type_until_end_of_turn(
                state, catalog, &[object], choices[0],
            )?));
        }
        Operation::ChooseBasicLandType { .. } => {
            return match host.basic_land_type_request_begin(state, catalog, entry, path.clone())? {
                Some(request) => Ok(pending_effect(
                    entry,
                    PendingInstruction::BasicLandType { request },
                )),
                None => Ok(completed(false)),
            };
        }
        Operation::ChooseCreatureType {
            excluded: _,
            effect,
        } => {
            return match effect {
                np_card_program::artifacts::CreatureTypeChoiceEffect::SetSubtypes { .. }
                | np_card_program::artifacts::CreatureTypeChoiceEffect::TreasureForControlledCreatures { .. } => {
                    match host.creature_type_request_begin(state, catalog, entry, path.clone())? {
                        Some(request) => Ok(pending_effect(
                            entry,
                            PendingInstruction::CreatureType { request },
                        )),
                        None => Ok(completed(false)),
                    }
                }
                np_card_program::artifacts::CreatureTypeChoiceEffect::ModifyMatching { .. } => {
                    Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "choose_creature_type modify_matching payload executor not yet wired",
                    ))
                }
                np_card_program::artifacts::CreatureTypeChoiceEffect::Destroy { .. } => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type destroy payload executor requires resumable destruction continuation",
                )),
                np_card_program::artifacts::CreatureTypeChoiceEffect::Result {
                    kind: np_card_program::artifacts::ChosenCreatureTypeResult::ControlledCreatureTreasure,
                    ..
                } => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type controlled_creature_treasure (Orcrist, Goblin-cleaver) is excluded from admission and lacks token-batch executor",
                )),
                np_card_program::artifacts::CreatureTypeChoiceEffect::Result { .. } => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type result payload executor not yet wired",
                )),
                np_card_program::artifacts::CreatureTypeChoiceEffect::ApnapGraveyardReturn => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type apnap_graveyard_return requires public choice event journal in events.rs",
                )),
            };
        }
        Operation::AddCountersToTargets {
            targets,
            kind,
            count,
            up_to,
            support_source_context,
            announced_target_count,
        } => {
            let amount = match count {
                np_card_program::artifacts::instruction::MultiTargetCounterAmount::Fixed(n) => *n,
                np_card_program::artifacts::instruction::MultiTargetCounterAmount::AnnouncedX => {
                    host.amounts_magnitude(
                        state,
                        catalog,
                        entry,
                        &AmountExpr::Captured(
                            np_card_program::artifacts::quantity::BoundAmountRef::AnnouncedX,
                        ),
                    )?
                }
                np_card_program::artifacts::instruction::MultiTargetCounterAmount::SplitTwo => {
                    if targets.as_slice() != [0, 1] || *announced_target_count
                        || support_source_context.is_some() || *kind != CounterKind::PlusOnePlusOne
                    {
                        return Err(invalid_state("invalid split-two counter target slots"));
                    }
                    let declared = single_declared_target_group_len(host, entry)?;
                    let original = declared.unwrap_or(entry.object.targets.len());
                    split_two_counter_share(original, declared.is_some() && *up_to == Some(2))?
                }
            };
            if amount == 0 {
                return Ok(completed(false));
            }
            let exclude_source = *support_source_context
                == Some(np_card_program::artifacts::instruction::SupportSourceContext::Permanent);
            let slots: Vec<usize> = if *announced_target_count && targets.is_empty() {
                (0..entry.object.targets.len()).collect()
            } else {
                targets.iter().map(|&slot| usize::from(slot)).collect()
            };
            let single_group_len = single_declared_target_group_len(host, entry)?;
            let requirements = if single_group_len.is_some() {
                Some(instruction_target_bindings(host, catalog, resolution_ability(host, catalog, entry)?, entry)?)
            } else {
                None
            };
            let mut seen = std::collections::BTreeSet::new();
            let mut legs = Vec::new();
            for slot_index in slots {
                if (up_to.is_some() && entry.object.targets.get(slot_index).is_none())
                    || single_group_len.is_some_and(|len| slot_index >= len)
                {
                    continue;
                }
                let Some(bound) = host.bindings_current_bound_target(state, entry, slot_index)? else {
                    continue;
                };
                if let Some(domains) = &requirements {
                    let requirement = domains.get(slot_index)
                        .ok_or_else(|| invalid_state("lost counter target requirement"))?;
                    if !host.actions_target_is_legal(
                        state, catalog, host.bindings_target_context(entry), requirement, &bound,
                    )? {
                        continue;
                    }
                }
                if *announced_target_count && targets.is_empty()
                    && matches!(count, np_card_program::artifacts::instruction::MultiTargetCounterAmount::Fixed(1))
                    && host.bindings_legal_target_object(state, catalog, entry, slot_index)?.is_none()
                {
                    continue;
                }
                let obj = object_operand(Some(bound))?;
                if exclude_source && entry.object.source == Some(obj) {
                    continue;
                }
                if !state
                    .object(obj)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                {
                    continue;
                }
                if !seen.insert(obj) {
                    continue;
                }
                legs.push(ResolvedCounterLeg {
                    object: obj,
                    counter: *kind,
                    direction: CounterDirection::Place,
                    amount,
                    cause: None,
                });
            }
            return Ok(completed(commit_counter_legs(host, state, catalog, entry, legs)?));
        }
        Operation::PlaceCounterKindsOnAnnouncedGroups { kinds } => {
            return host.counter_placement_place_kinds_on_announced_groups(state, catalog, entry, kinds);
        }
        Operation::ApplyCreatureClause { group, action } => {
            let ability = resolution_ability(host, catalog, entry)?
                .ok_or_else(|| invalid_state("missing creature clause ability"))?;
            let domain = ability.target_groups.get(usize::from(*group))
                .filter(|domain| domain.id.0 == *group)
                .ok_or_else(|| invalid_state("missing creature clause target group"))?;
            return host.counter_placement_apply_creature_clause(state, catalog, entry, domain, *action);
        }
        Operation::CounterContextStack { destination } => {
            let np_rules_state_data::events::occurrences::TriggerContext::Cast { spell, .. } = entry.trigger_context else {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "counter_context_stack requires TriggerContext::Cast or StackId binding",
                ));
            };
            let Some(stack_id) = host.scheduler_stack(state)
                .iter()
                .find(|item| {
                    item.object.kind == StackKind::Spell && item.object.source == Some(spell)
                })
                .map(|item| item.id)
            else {
                return Ok(completed(false));
            };
            let dest = match destination {
                np_card_program::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    CounterDestination::Graveyard
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::Exile => {
                    CounterDestination::Exile
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    CounterDestination::OwnerHand
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    CounterDestination::OwnerLibraryTop
                }
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    CounterDestination::OwnerLibraryBottom
                }
            };
            let outcome = host.counter_followup_counter_context_target_with_destination(
                catalog, state, entry, stack_id, dest,
            )?;
            let countered = matches!(outcome, CounterOutcome::Countered { .. });
            match outcome {
                CounterOutcome::Countered { snapshot, .. }
                | CounterOutcome::Uncounterable { snapshot } => {
                    host.counter_followup_record_snapshot(state, entry.id, snapshot)?;
                }
                CounterOutcome::Missing => {}
            }
            return Ok(completed(countered));
        }
        Operation::SuspectSourceAttachment => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(attached_host) =
                host.attached_permanent_resolve_attached_permanent(state, catalog, source, &[], None)?
            else {
                return Ok(completed(false));
            };
            host.state_set_suspected(state, attached_host, true)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::SuspectSource => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            host.state_set_suspected(state, source, true)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::ClearSuspected { predicate } => {
            let targets: Vec<ObjectRef> = match predicate {
                Some(pred) => {
                    host.layers_select_battlefield(state, catalog, pred, match_context(entry))?
                }
                None => state
                    .battlefield()
                    .filter(|card| !card.phased_out && host.state_is_suspected(state, card.reference()))
                    .map(|card| card.reference())
                    .collect(),
            };
            let mut changed = false;
            for permanent in targets {
                if host.state_is_suspected(state, permanent) {
                    host.state_set_suspected(state, permanent, false)
                        .map_err(|error| effect_error(entry, error))?;
                    changed = true;
                }
            }
            return Ok(completed(changed));
        }
        Operation::PlaceScaledCountersOnThreeCreatures => {
            return host.counter_placement_place_scaled_counters(state, catalog, entry);
        }
        Operation::PlaceCounterGroups { placements } => {
            let ability = resolution_ability(host, catalog,entry)?
                .ok_or_else(|| invalid_state("paired counters lost their ability"))?;
            let [first,second] = ability.target_groups.as_slice() else {
                return Err(invalid_state("paired counters lost a group"));
            };
            let mut bound = Vec::new();
            for (group, &(kind,count)) in [first,second].into_iter().zip(placements) {
                for target in host.bindings_bound_target_group(entry,group.id.0)? {
                    if host.actions_target_is_legal(state,catalog,host.bindings_target_context(entry),&group.requirement,target)? {
                        bound.push((object_operand(Some(*target))?, kind, count));
                    }
                }
            }
            // Lock legality once. Placement instructions are distinct events,
            // including when the same permanent was chosen for both.
            let mut changed = false;
            for (object,kind,count) in bound {
                changed |= commit_counter_legs(host, state,catalog,entry,vec![ResolvedCounterLeg {
                    object, counter:kind, direction:CounterDirection::Place, amount:count,cause:cause(entry),
                }])?;
            }
            return Ok(completed(changed));
        }
        Operation::Endure { amount: _ } => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "endure requires interactive counter-or-spirit-token choice",
            ));
        }
        Operation::ReanimateWithFollowup { .. }
        | Operation::ReanimateControllerGraveyardTop { .. } => {
            return start_zone_change(host, state, catalog, entry, operation, target, path);
        }
        Operation::ReanimateContextCardLki { .. }
        | Operation::ReturnContextCardLkiToOwnerHand { .. }
        | Operation::ReanimateAttachmentDeparture { .. } => {
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::ProhibitDamageGroupBlocking => {
            let ability = resolution_ability(host, catalog, entry)?
                .ok_or_else(|| invalid_state("damage group lost its spell"))?;
            let [group] = ability.target_groups.as_slice() else {
                return Err(invalid_state("damage group lost its target declaration"));
            };
            let mut survivors = Vec::new();
            for target in host.bindings_bound_target_group(entry, group.id.0)? {
                if host.actions_target_is_legal(state, catalog, host.bindings_target_context(entry),
                    &group.requirement, target)?
                {
                    survivors.push(object_operand(Some(*target))?);
                }
            }
            for &object in &survivors {
                host.layers_add_declaration_restriction_until_end_of_turn(state, catalog, object,
                    np_card_program::combat_spec::DeclarationRestriction::CantBlock)?;
            }
            return Ok(completed(!survivors.is_empty()));
        }
        Operation::LockControllerLifeTotalUntilEndOfTurn => {
            if !state.player(entry.object.controller)?.in_game {
                return Ok(completed(false));
            }
            host.events_lock_life_total_this_turn(state, entry.object.controller);
            return Ok(completed(true));
        }
        Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only } => {
            host.events_prohibit_life_gain_this_turn(state, entry.object.controller, *opponents_only);
            return Ok(completed(true));
        }
        Operation::ProhibitPreventionUntilEndOfTurn => {
            host.events_prohibit_prevention_this_turn(state);
            return Ok(completed(true));
        }
        Operation::AddTargetColorUntilEndOfTurn { color, .. } => {
            host.layers_add_permanent_color_until_end_of_turn(state,catalog,object_operand(target)?,*color)?;
            return Ok(completed(true));
        }
        Operation::SetTargetZoneColor { colors, .. } => {
            let colors = colors.clone();
            let changed = match target {
                Some(Target::Object { object }) => host.layers_set_source_characteristics_for_duration(
                    state, catalog, object, None, None, None, Some(colors), None, Vec::new(),
                    false, false, false, np_card_program::layer_spec::Duration::ZoneObject,
                )?,
                Some(Target::Stack { stack }) => {
                    let Some(source) = host.scheduler_stack(state).iter().find(|item| {
                        item.id == stack && item.object.kind == StackKind::Spell
                    }).and_then(|item| item.object.source) else {
                        return Ok(completed(false));
                    };
                    host.layers_set_stack_spell_color(state, catalog, source, colors)?;
                    true
                }
                None => false,
                _ => return Err(invalid_state("fixed color target is neither a spell nor a permanent")),
            };
            return Ok(completed(changed));
        }
        Operation::SetTargetGroupColorUntilEndOfTurn { color } => {
            let ability = resolution_ability(host, catalog, entry)?
                .ok_or_else(|| invalid_state("group color spell lacks its ability"))?;
            let [group] = ability.target_groups.as_slice() else {
                return Err(invalid_state("group color spell lacks its creature group"));
            };
            // Resolution starts if any target is legal. Check every member before
            // changing any colors, which can themselves affect targeting legality.
            let mut recipients = Vec::new();
            for binding in host.bindings_bound_target_group(entry, group.id.0)? {
                if host.actions_target_is_legal(
                    state, catalog, host.bindings_target_context(entry), &group.requirement, binding,
                )? {
                    recipients.push(object_operand(Some(*binding))?);
                }
            }
            let mut changed = false;
            for subject in recipients {
                changed |= host.layers_set_source_characteristics_until_end_of_turn(
                    state, catalog, subject, None, None, None, Some(vec![*color]),
                    None, Vec::new(), false, false, false,
                )?;
            }
            return Ok(completed(changed));
        }
        Operation::GrantTemporaryBounceActivation { .. } => {
            return host.temporary_activation_publish(state, catalog, entry);
        }
        Operation::GrantTemporaryLandMana { grant } => {
            return host.modifiers_grant_temporary_land_mana(state, catalog, entry, *grant);
        }
        Operation::ModifyAnnouncedCreatures { modifier } => {
            let count = single_declared_target_group_len(host, entry)?
                .filter(|&count| count == entry.object.targets.len())
                .ok_or_else(|| invalid_state("Announced modifier lost its exact target group"))?;
            let mut recipients = Vec::with_capacity(count);
            for slot in 0..count {
                if let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, slot)? {
                    recipients.push(subject);
                }
            }
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
            return Ok(completed(true));
        }
        Operation::GrantFlyingToAnnouncedAttackers => {
            let announced = host.bindings_bound_target_group(entry, 0)?;
            if announced.len() > 7 || announced.len() != entry.object.targets.len() {
                return Err(invalid_state("attacker flying lost its announced group"));
            }
            let mut recipients = Vec::new();
            for slot in 0..announced.len() {
                if let Some(object) = host.bindings_legal_bound_object(state, catalog, entry, slot)? {
                    recipients.push(object);
                }
            }
            host.layers_add_until_end_of_turn_set(state, catalog, &recipients,
                np_card_program::layer_spec::Modifier { keywords: vec![Keyword::Flying], ..Default::default() },
            )?;
            return Ok(completed(!recipients.is_empty()));
        }
        Operation::ModifyTargets {
            targets,
            modifier,
            up_to,
            condition,
        } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("modify_targets modifier must be valid"));
            }
            let ctx = match_context(entry);
            let single_group_len = single_declared_target_group_len(host, entry)?;
            let mut seen = std::collections::BTreeSet::new();
            let mut recipients = Vec::new();
            for &slot in targets {
                let slot_index = usize::from(slot);
                if (up_to.is_some() && entry.object.targets.get(slot_index).is_none())
                    || single_group_len.is_some_and(|len| slot_index >= len)
                {
                    continue;
                }
                let obj = if single_group_len.is_some() {
                    let Some(object) = host.bindings_legal_bound_object(state, catalog, entry, slot_index)? else {
                        continue;
                    };
                    object
                } else {
                    let Some(bound) = host.bindings_current_bound_target(state, entry, slot_index)? else {
                        continue;
                    };
                    object_operand(Some(bound))?
                };
                if !state
                    .object(obj)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                {
                    continue;
                }
                if let Some(predicate) = condition {
                    let Some(facts) = host.layers_current_characteristics(state, catalog, obj)? else {
                        continue;
                    };
                    if !host.layers_matches(&facts, predicate, ctx) {
                        continue;
                    }
                }
                if seen.insert(obj) {
                    recipients.push(obj);
                }
            }
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            host.layers_add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
            return Ok(completed(true));
        }
        Operation::ChooseAttackingTokenDestinations { .. } => {
            return host.tokens_attacking_begin(state, catalog, entry, operation);
        }
        Operation::ExileSourceAttachment { relation: _ } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(attached_host) =
                host.attached_permanent_resolve_attached_permanent(state, catalog, source, &[], None)?
            else {
                return Ok(completed(false));
            };
            let proposal = ZoneProposal::for_object(state, attached_host, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            let options = np_rules_state_data::events::ZoneOptions {
                cause: if catalog.schema_version() >= 5 {
                    cause(entry)
                } else {
                    None
                },
                ..np_rules_state_data::events::ZoneOptions::default()
            };
            let draft = match host.events_prepare_zone_with_options(
                state,
                catalog,
                vec![proposal],
                options,
            )
            .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => draft,
                ZoneProgress::Awaiting(_) => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "exile_source_attachment replacement selection requires continuation support",
                    ));
                }
            };
            let demands = host.zone_results_departure_demands(catalog, entry, Some(path))?;
            let arrivals = host.events_commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!arrivals.is_empty()));
        }
        Operation::DestroySourceAttachment {
            relation: _,
            required_card_type,
        } => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let required_types: &[CardType] = match required_card_type {
                Some(card_type) => std::slice::from_ref(card_type),
                None => &[],
            };
            let Some(attached_host) = host.attached_permanent_resolve_attached_permanent(
                state,
                catalog,
                source,
                required_types,
                None,
            )?
            else {
                return Ok(completed(false));
            };
            let proposal = np_rules_state_data::events::destruction_regeneration::DestructionProposal {
                subject: attached_host,
                cause: np_rules_state_data::events::destruction_regeneration::DestructionCause::Effect {
                    event: cause(entry),
                },
                regeneration: np_card_program::artifacts::recipient::RegenerationPolicy::Allowed,
            };
            let draft = match host.events_prepare_destruction_progress(
                state,
                catalog,
                vec![proposal],
                Vec::new(),
            )
            .map_err(|error| effect_error(entry, error))?
            {
                DestructionProgress::Complete(draft) => draft,
                DestructionProgress::Awaiting(_) => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "destroy_source_attachment replacement selection requires continuation support",
                    ));
                }
            };
            let demands = host.zone_results_departure_demands(catalog, entry, Some(path))?;
            let (arrivals, _outcome) = host.draft_commit_destruction_with_demands(draft, state, catalog, demands)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!arrivals.is_empty()));
        }
        Operation::TapSourceAttachment {
            relation,
            unattach_equipment,
        } => {
            if *unattach_equipment {
                if *relation != np_card_program::artifacts::instruction::SourceAttachmentRelation::EnchantedObject {
                    return Err(invalid_artifact("unattach rider requires enchanted permanent"));
                }
                return Ok(completed(host.modifiers_tap_and_unattach_enchanted_equipment(
                    state, catalog, entry,
                )?));
            }
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let changed =
                host.attached_permanent_tap_attached(state, catalog, entry, source, &[], None)?;
            return Ok(completed(changed));
        }
        Operation::TapEventObject { source } => {
            let Some(object) =
                resolve_live_event_object(host, state, entry, *source, "tap_event_object")?
            else {
                return Ok(completed(false));
            };
            let changed = host.events_commit_ordinary_tap(
                state,
                catalog,
                object,
                true,
                np_rules_state_data::events::tap::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::ProhibitNextUntapEventObject { source, steps } => {
            let object = if *source == EventObjectRef::PermanentObject {
                let np_rules_state_data::events::occurrences::TriggerContext::Tap { event } = &entry.trigger_context else {
                    return Err(invalid_state("land untap prohibition requires a committed mana tap"));
                };
                let Some(EventKind::TapChanged {
                    before,
                    tapped: true,
                    cause: np_rules_state_data::events::tap::CommittedTapCause::ManaCost { positive_output: true },
                    ..
                }) = host.events_event_at(state, *event).map(|row| &row.kind) else {
                    return Err(invalid_state("land untap prohibition lacks a paid mana receipt"));
                };
                if *steps != 1 || !before.has_type(np_card_program::artifacts::CardType::Land) {
                    return Err(invalid_state("invalid land untap prohibition"));
                }
                state.object(before.reference).ok()
                    .filter(|card| card.zone == Zone::Battlefield && !card.phased_out)
                    .map(|_| before.reference)
            } else {
                resolve_live_event_object(host, state, entry, *source, "prohibit_next_untap_event_object")?
            };
            let Some(object) = object else {
                return Ok(completed(false));
            };
            host.state_prohibit_next_untap(state, object, *steps)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::PhaseOutSource => {
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let event = host.events_commit_effect_phase_out(
                state,
                catalog,
                entry,
                &[source],
                np_rules_state_data::layers::PhaseReturn::Untap,
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::MoveEnchantedCreature { .. }
        | Operation::MoveEventCardToOwnerZone { .. }
        | Operation::ExileDeathArrivals
        | Operation::Haunt { .. }
        | Operation::ExileDeathForReflexive { .. }
        | Operation::ExileDistinctControllerTargets
        | Operation::ReturnDistinctOpponentPermanentsToHand
        | Operation::GrantCastPermission {
            grant: np_card_program::artifacts::instruction::CastPermissionGrant::LinkedSubtypeDeathCast {
                phase: np_card_program::artifacts::instruction::LinkedDeathCastPhase::Exile,
                ..
            },
        } => {
            return start_zone_change(host, state, catalog, entry, operation, None, path);
        }
        Operation::GrantCastPermission { grant } => {
            return host.cast_permissions_execute_grant_cast_permission(state, catalog, entry, grant);
        }
        Operation::ExileDeathArrivalsThenReturnTargetToHand { target } => {
            return host.conditional_zone_moves_execute_exile_death_arrivals_then_return_target_to_hand(
                state, catalog, entry, *target,
            );
        }
        Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target } => {
            return host.conditional_zone_moves_execute_shuffle_target_into_library_then_owner_discovers(
                state, catalog, entry, *target, path,
            );
        }
        Operation::ReanimateGraveyardTargetsWithSelfDamage => {
            return host.conditional_zone_moves_execute_reanimate_graveyard_targets_with_self_damage(
                state, catalog, entry, path,
            );
        }
        Operation::ExileTopAndChooseForPlay { count, duration } => {
            return host.exile_top_choose_execute_exile_top_and_choose_for_play(
                state, catalog, entry, *count, *duration, path,
            );
        }
        Operation::CastFromTopLibrary { .. } => {
            return Err(invalid_state("Top library cast requires the native resolution window"));
        }
        Operation::DungeonRunestoneCaverns => {
            return Err(invalid_state("Runestone Caverns requires resolving paid play, land quota and repeated child actions"));
        }
        Operation::DungeonThroneOfTheDeadThree => {
            return host.throne_start(state, catalog, entry, path.clone());
        }
        Operation::DungeonMadWizardLair => return host.venture_wizard_start(state, catalog, entry),
        Operation::BoundedHandCast { .. } => {
            return host.bounded_hand_cast_execute_bounded_hand_cast(state, catalog, entry, path);
        }
        Operation::CastTargetedGraveyardSpell {
            source,
            owner,
            payment,
            exile_on_graveyard,
            mana_value_max,
            types_any,
            subtype,
            allow_land_play,
        } => {
            return host.cast_targeted_graveyard_execute_cast_targeted_graveyard(
                state,
                catalog,
                entry,
                source,
                *owner,
                *payment,
                *exile_on_graveyard,
                *mana_value_max,
                types_any,
                subtype.as_deref(),
                *allow_land_play,
                path,
            );
        }
        Operation::ExileDiscardedCardForPlay { duration } => {
            let np_rules_state_data::events::occurrences::TriggerContext::Discard {
                event: discard_event,
            } = entry.trigger_context
            else {
                return Err(invalid_state(
                    "exile_discarded_card_for_play requires a discard trigger context",
                ));
            };
            let Some(EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination,
                to,
                ..
            }) = host.events_event_at(state, discard_event).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "exile_discarded_card_for_play discard context lacks a hand zone change",
                ));
            };
            let (Some(discarded), Zone::Graveyard) = (*to, *destination) else {
                // Redirected away from graveyard (e.g., Madness or replacement) — fail closed.
                return Ok(completed(false));
            };
            let Ok(card) = state.object(discarded) else {
                return Ok(completed(false));
            };
            if card.zone != Zone::Graveyard {
                // Card already left graveyard (CR 400.7) — fail closed without granting permission.
                return Ok(completed(false));
            }
            let proposals = vec![
                ZoneProposal::for_object(state, discarded, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?,
            ];
            let ZoneProgress::Complete(draft) =
                host.events_prepare_zone_change(state, catalog, proposals)
                    .map_err(|error| effect_error(entry, error))?
            else {
                return Err(invalid_state(
                    "exile_discarded_card_for_play encountered an unrepresented destination choice",
                ));
            };
            let mut demands = std::collections::BTreeMap::new();
            demands.insert(discarded, DepartureDemand::default());
            let arrivals = host.events_commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if arrivals.is_empty()
                || arrivals
                    .iter()
                    .all(|arrival| arrival.destination != Zone::Exile)
            {
                // Exile was replaced/redirected — fail closed with no phantom play permission.
                return Ok(completed(false));
            }
            let proof = host.events_publish_face_up_exile_with_duration(
                state,
                entry.object.controller,
                &arrivals,
                Some(discard_event),
                np_rules_state_data::state::PermittedPlayPrice::Printed,
                np_rules_state_data::state::PlayPermissionDuration::from_impulse_duration(*duration),
            )
            .map_err(|error| effect_error(entry, error))?;
            if proof.arrivals().is_empty() {
                return Ok(completed(false));
            }
            host.state_bank_play_permissions(state, &proof)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::GrantSetDeclarationRestriction {
            predicate,
            restriction,
        } => {
            restriction.validate(catalog.schema_version())?;
            let recipients =
                host.layers_select_battlefield(state, catalog, predicate, match_context(entry))?;
            let mut applied = false;
            for permanent in recipients {
                let is_creature = host.layers_current_characteristics(state, catalog, permanent)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature));
                if !is_creature {
                    continue;
                }
                host.layers_add_declaration_restriction_until_end_of_turn(
                    state,
                    catalog,
                    permanent,
                    restriction.clone(),
                )?;
                applied = true;
            }
            return Ok(completed(applied));
        }
        Operation::DestroyForControllerTokens { .. } | Operation::DestroyTargets { .. } | Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::DestroyEventObject { .. } => {
            let proposals = sweep_proposals(host, state, catalog, entry, operation)?;
            if proposals.is_empty() {
                if let Operation::DestroyForControllerTokens { token, destroyed_only: false, graveyard_only: false } = operation
                    && !entry.object.targets.is_empty()
                    && let Some(object) = host.bindings_legal_target_object(state, catalog, entry, 0)?
                {
                    let controller = state.object(object)?.controller;
                    return host.tokens_create_for_controllers(state, catalog, entry, token, vec![controller]);
                }
                return Ok(completed(false));
            }
            let progress = host.events_prepare_destruction_progress(state, catalog, proposals, Vec::new())
                .map_err(|error| effect_error(entry, error))?;
            return finish_sweep_destruction(host, state, catalog, entry, path, progress);
        }
        Operation::DestroyAllWithFollowup {
            batch,
            scope,
            followup,
        } => {
            return execute_destroy_all_with_followup(host, 
                state, catalog, entry, path, batch, scope, followup,
            );
        }
        Operation::AttachSourceAura => {
            return host.controlled_attachment_set_attach_source_aura(state, catalog, entry);
        }
        Operation::AttachTargetAuraOrEquipment => {
            return host.controlled_attachment_set_attach_announced_pair(state, catalog, entry);
        }
        Operation::AttachTargetEquipment { to_source } => {
            return Ok(completed(host.modifiers_attach_target_equipment(
                state, catalog, entry, *to_source,
            )?));
        }
        Operation::AttachTargetToEntry { target } => {
            return Ok(completed(host.modifiers_attach_target_to_entry(
                state, catalog, entry, *target,
            )?));
        }
        Operation::AttachSourceToEntry => {
            return Ok(completed(host.modifiers_attach_source_to_entry(
                state, catalog, entry,
            )?));
        }
        Operation::AttachEntryToTarget { target } => {
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let target_obj = object_operand(Some(bound))?;
            return Ok(completed(host.modifiers_attach_entry_to_target(
                state, catalog, entry, target_obj,
            )?));
        }
        Operation::CreateEmblem(spec) => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("create_emblem requires artifact schema 6"));
            }
            let Some(definition) = catalog.emblem(&spec.emblem_id) else {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    format!(
                        "create_emblem emblem '{}' is not registered in catalog",
                        spec.emblem_id
                    ),
                ));
            };
            let recipients = host.bindings_bound_player_set(state, entry, &spec.recipient)?;
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            let mut created = false;
            for seat in recipients {
                for _ in 0..spec.count {
                    host.state_create_emblem(state, 
                            seat,
                            definition.id.clone(),
                            definition.ability_ids.clone(),
                            entry.object.source,
                        )
                        .map_err(|error| effect_error(entry, error))?;
                    created = true;
                }
            }
            return Ok(completed(created));
        }
        Operation::DamageWithDeathExile {
            amount,
            target,
            scope,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "damage_with_death_exile requires artifact schema 6",
                ));
            }
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            host.bindings_validate_targeted_damage_source(entry)?;
            let damage_source = host.batch_damage_source_or(state, catalog, entry, "damage_with_death_exile requires a bound damage source")?;
            let dmg = host.amounts_magnitude(state, catalog, entry, amount)?;
            if dmg == 0 {
                return Ok(completed(false));
            }
            let (damage_target, target_object) = match bound {
                Target::Player { seat } => (np_rules_state_data::events::DamageTarget::Player(seat), None),
                Target::Object { object } => (np_rules_state_data::events::DamageTarget::Object(object), Some(object)),
                Target::Stack { .. } => {
                    return Err(invalid_state(
                        "damage_with_death_exile target cannot be a stack item",
                    ));
                }
            };
            let progress = host.events_prepare_damage_with_catalog(
                state,
                catalog,
                vec![DamageProposal {
                    source: damage_source,
                    target: damage_target,
                    amount: dmg,
                    combat: false,
                }],
            )
            .map_err(|error| effect_error(entry, error))?;
            match progress {
                DamageProgress::Complete(draft) => {
                    let before = host.events_tail(state);
                    host.events_commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                        .map_err(|error| effect_error(entry, error))?;
                    let dealt_objects: Vec<ObjectRef> = host.events_events_after(state, before)
                        .iter()
                        .filter_map(|row| match row.kind {
                            EventKind::Damage {
                                target: np_rules_state_data::events::DamageTarget::Object(object),
                                dealt,
                                ..
                            } if dealt > 0 => Some(object),
                            _ => None,
                        })
                        .collect();
                    let mut to_mark: Vec<ObjectRef> = Vec::new();
                    match *scope {
                        DeathExileScope::TargetIncarnation => {
                            if let Some(obj) = target_object {
                                to_mark.push(obj);
                            }
                        }
                        DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation => {
                            if let Some(obj) = target_object {
                                if host.layers_current_characteristics(state, catalog, obj)?.is_some_and(
                                    |facts| {
                                        facts.has_type(CardType::Creature)
                                            || facts.has_type(CardType::Planeswalker)
                                    },
                                ) {
                                    to_mark.push(obj);
                                }
                            }
                        }
                        DeathExileScope::DealtCreatureIncarnations => {
                            for obj in dealt_objects {
                                if host.layers_current_characteristics(state, catalog, obj)?
                                    .is_some_and(|facts| facts.has_type(CardType::Creature))
                                {
                                    to_mark.push(obj);
                                }
                            }
                        }
                        DeathExileScope::DealtPermanentIncarnations => {
                            to_mark.extend(dealt_objects);
                        }
                    }
                    let turn_seq = state.turn_sequence();
                    for obj in to_mark {
                        host.events_mark_death_exile(&mut state.death_exile_marks, obj, *scope, turn_seq);
                    }
                    return Ok(completed(true));
                }
                DamageProgress::Awaiting(_) => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "damage_with_death_exile replacement choice requires continuation support",
                    ));
                }
            }
        }
        Operation::FightWithEnchantedCreature { target } => {
            let proposals = host.attached_permanent_prepare_enchanted_fight(state, catalog, entry, *target)?;
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = host.events_prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry, error))?;
            return finish_damage(host, state, catalog, entry, progress);
        }
        Operation::TargetPowerToOtherCreaturesAndOpponents { .. }
        | Operation::CreatureCohortDamageToControllers { .. } => {
            let proposals = host.batch_canonical_prepare_creature_cohort(state, catalog, entry, operation)?;
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = host.events_prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry,error))?;
            return finish_damage(host, state, catalog, entry, progress);
        }
        Operation::CreaturePowerDamageBy {
            source,
            recipient,
            mode,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "creature_power_damage_by requires artifact schema 6",
                ));
            }
            let effect = CanonicalEffect::CreaturePowerDamage {
                source: (*source).into(),
                recipient: (*recipient).into(),
                mode: *mode,
            };
            let Some(PreparedCanonicalEffect::Damage(proposals)) =
                host.batch_canonical_prepare(state, catalog, entry, &effect, cause(entry))?
            else {
                return Err(invalid_state(
                    "creature_power_damage_by did not prepare damage proposals",
                ));
            };
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = host.events_prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry, error))?;
            return finish_damage(host, state, catalog, entry, progress);
        }
        Operation::Station => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("station requires artifact schema 6"));
            }
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(paid) = entry.paid_cost.as_ref() else {
                return Err(invalid_state(
                    "station requires a paid cost receipt binding the tapped creature",
                ));
            };
            if paid.announced_source != source {
                return Err(invalid_state(
                    "station paid cost receipt names a different source",
                ));
            }
            let mut tapped = paid.objects.iter().filter(|object| object.tap_paid);
            let Some(paid_tapped) = tapped.next() else {
                return Err(invalid_state(
                    "station requires a paid tapped creature cost",
                ));
            };
            if tapped.next().is_some() {
                return Err(invalid_state(
                    "station expected exactly one paid tapped creature cost",
                ));
            }
            let power = if state
                .object(paid_tapped.object)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                host.layers_current_characteristics(state, catalog, paid_tapped.object)?
                    .and_then(|facts| facts.power)
            } else {
                host.events_departure(state, paid_tapped.object)
                    .and_then(|receipt| receipt.effective())
                    .and_then(|facts| facts.power)
            };
            let Some(power) = power else {
                return Ok(completed(false));
            };
            let counters = u32::try_from(power).unwrap_or(0);
            if counters == 0 {
                return Ok(completed(false));
            }
            place_counters(host, state, catalog, entry, source, CounterKind::Charge, counters)?;
            return Ok(completed(true));
        }
        Operation::Incubate {
            amount,
            repetitions,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("incubate requires artifact schema 6"));
            }
            if *repetitions == 0 {
                return Ok(completed(false));
            }
            let Some(source) = entry.object.source else {
                return Err(invalid_state("incubate requires source provenance"));
            };
            let controller = entry.object.controller;
            if !state.player(controller).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let mut created = Vec::with_capacity(usize::try_from(*repetitions).unwrap_or(0));
            for _ in 0..*repetitions {
                let token = host.state_create_synthetic_incubator_token(state, catalog, controller, controller, source)
                    .map_err(|error| effect_error(entry, error))?;
                created.push(token);
            }
            host.events_publish_created_token_entries(state, catalog, controller, &created)
                .map_err(|error| effect_error(entry, error))?;
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count > 0 {
                let legs = created
                    .iter()
                    .copied()
                    .map(|object| ResolvedCounterLeg {
                        object,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: CounterDirection::Place,
                        amount: count,
                        cause: cause(entry),
                    })
                    .collect();
                commit_counter_legs(host, state, catalog, entry, legs)?;
            }
            return Ok(completed(true));
        }
        Operation::CreateTokenThenCounters { token, amount } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "create_token_then_counters requires artifact schema 6",
                ));
            }
            let Some(registered) = catalog.token(&token.id) else {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "create_token_then_counters requires inline TokenDefinition runtime storage or catalog token registration",
                ));
            };
            if registered.name != token.name
                || registered.card_types != token.card_types
                || registered.legendary != token.legendary
                || registered.subtypes != token.subtypes
                || registered.colors != token.colors
                || registered.power != token.power
                || registered.toughness != token.toughness
                || registered.keywords != token.keywords
                || registered.abilities != token.abilities
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "create_token_then_counters token definition differs from registered catalog token",
                ));
            }
            let created = host.tokens_create_with_flags(
                state,
                catalog,
                entry,
                &token.id,
                entry.object.controller,
                1,
                false,
                false,
                None,
                false,
            )?;
            if created.is_empty() {
                return Ok(completed(false));
            }
            let count = host.amounts_magnitude(state, catalog, entry, amount)?;
            if count > 0 {
                let legs = created
                    .iter()
                    .copied()
                    .map(|object| ResolvedCounterLeg {
                        object,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: CounterDirection::Place,
                        amount: count,
                        cause: None,
                    })
                    .collect();
                commit_counter_legs(host, state, catalog, entry, legs)?;
            }
            return Ok(completed(true));
        }
        Operation::ChooseDamageSource {
            source_predicate, ..
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "choose_damage_source requires artifact schema 6",
                ));
            }
            if !state
                .player(entry.object.controller)
                .is_ok_and(|seat| seat.in_game)
            {
                return Ok(completed(false));
            }
            let candidates =
                choose_damage_source_candidates(host, state, catalog, entry, source_predicate)?;
            if candidates.is_empty() {
                return Ok(completed(false));
            }
            let request = ChooseDamageSourceRequest {
                actor: entry.object.controller,
                candidates,
                path: path.clone(),
            };
            return Ok(pending_effect(
                entry,
                PendingInstruction::ChooseDamageSource { request },
            ));
        }
        Operation::RemoveCounters {
            target,
            kind,
            count,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("remove_counters requires artifact schema 6"));
            }
            let subject = match target {
                Some(slot) => {
                    let Some(bound) =
                        host.bindings_current_bound_target(state, entry, usize::from(*slot))?
                    else {
                        return Ok(completed(false));
                    };
                    object_operand(Some(bound))?
                }
                None => {
                    let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                        return Ok(completed(false));
                    };
                    source
                }
            };
            if !state.object(subject).is_ok_and(|card|
                card.zone == Zone::Battlefield && !card.phased_out
                    || (target == &Some(0) && *kind == CounterKind::Time
                        && host.state_counter_subject_is_live(state, card, *kind)))
            {
                return Ok(completed(false));
            }
            return Ok(completed(commit_counter_legs(host, 
                state, catalog, entry,
                vec![ResolvedCounterLeg {
                    object: subject,
                    counter: *kind,
                    direction: CounterDirection::Remove,
                    amount: *count,
                    cause: cause(entry),
                }],
            )?));
        }
        Operation::DoubleCountersOnTargets {
            targets,
            kind,
            announced_target_count,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "double_counters_on_targets requires artifact schema 6",
                ));
            }
            let slots: Vec<usize> = if *announced_target_count && targets.is_empty() {
                (0..entry.object.targets.len()).collect()
            } else {
                targets.iter().map(|&slot| usize::from(slot)).collect()
            };
            let mut seen = std::collections::BTreeSet::new();
            let mut legs = Vec::new();
            let op_cause = cause(entry);
            for slot_index in slots {
                let priced_spell = entry.object.kind == StackKind::Spell
                    && resolution_ability(host, catalog, entry)?.is_some_and(|ability|
                        ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some()));
                let obj = if *announced_target_count && targets.is_empty()
                    && (entry.object.kind == StackKind::ActivatedAbility || priced_spell)
                    && entry.reflexive_body.is_empty()
                    && single_declared_target_group_len(host, entry)? == Some(entry.object.targets.len())
                {
                    let Some(object) = host.bindings_legal_target_object(state,catalog,entry,slot_index)? else {
                        continue;
                    };
                    object
                } else {
                    let Some(bound) = host.bindings_current_bound_target(state,entry,slot_index)? else {
                        continue;
                    };
                    object_operand(Some(bound))?
                };
                let Ok(card) = state.object(obj) else {
                    continue;
                };
                if card.zone != Zone::Battlefield || card.phased_out || !seen.insert(obj) {
                    continue;
                }
                match kind {
                    Some(counter_kind) => {
                        let current = card
                            .counters
                            .get(counter_kind.name())
                            .copied()
                            .unwrap_or(0);
                        if current > 0 {
                            legs.push(ResolvedCounterLeg {
                                object: obj,
                                counter: *counter_kind,
                                direction: CounterDirection::Place,
                                amount: current,
                                cause: op_cause,
                            });
                        }
                    }
                    None => {
                        for (name, &current) in &card.counters {
                            if current == 0 {
                                continue;
                            }
                            let Some(counter_kind) = CounterKind::for_name(name) else {
                                return Err(Error::new(
                                    ErrorCode::UnsupportedCapability,
                                    format!(
                                        "double_counters_on_targets encountered unsupported counter kind '{name}'"
                                    ),
                                ));
                            };
                            legs.push(ResolvedCounterLeg {
                                object: obj,
                                counter: counter_kind,
                                direction: CounterDirection::Place,
                                amount: current,
                                cause: op_cause,
                            });
                        }
                    }
                }
            }
            if legs.is_empty() {
                return Ok(completed(false));
            }
            let prepared =
                host.events_prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
                    .map_err(|error| effect_error(entry, error))?;
            let receipts = host.events_commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!receipts.is_empty()));
        }
        Operation::MoveCounters {
            from,
            to,
            kind,
            count,
            optional,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("move_counters requires artifact schema 6"));
            }
            if *optional {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "optional move_counters requires an optional choice continuation",
                ));
            }
            if host.choose_option_chosen_transfer(operation) {
                let kinds = host.choose_option_transfer_domain(state,catalog,entry)?;
                return match kinds.as_slice() {
                    [] => Ok(completed(false)),
                    [only] => host.choose_option_transfer_one(state,catalog,entry,*only),
                    _ => {
                        let request = host.choose_option_chooseoptionrequest_prepare(state,catalog,entry,path.clone())?
                            .ok_or_else(|| invalid_state("Missing counter transfer prompt"))?;
                        Ok(pending_effect(entry,PendingInstruction::ChooseOption { request }))
                    }
                };
            }
            let from_obj = match from {
                Some(slot) => {
                    let Some(bound) =
                        host.bindings_current_bound_target(state, entry, usize::from(*slot))?
                    else {
                        return Ok(completed(false));
                    };
                    object_operand(Some(bound))?
                }
                None => {
                    let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                        return Ok(completed(false));
                    };
                    source
                }
            };
            let to_obj = match to {
                Some(slot) => {
                    let Some(bound) =
                        host.bindings_current_bound_target(state, entry, usize::from(*slot))?
                    else {
                        return Ok(completed(false));
                    };
                    object_operand(Some(bound))?
                }
                None => {
                    let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                        return Ok(completed(false));
                    };
                    source
                }
            };
            if from_obj == to_obj {
                return Ok(completed(false));
            }
            let Ok(from_card) = state.object(from_obj) else {
                return Ok(completed(false));
            };
            if from_card.zone != Zone::Battlefield || from_card.phased_out {
                return Ok(completed(false));
            }
            let to_live = state
                .object(to_obj)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
            if !to_live {
                return Ok(completed(false));
            }
            let op_cause = cause(entry);
            let mut legs = Vec::new();
            match kind {
                Some(counter_kind) => {
                    let available = from_card
                        .counters
                        .get(counter_kind.name())
                        .copied()
                        .unwrap_or(0);
                    let move_amount = count.map_or(available, |n| available.min(n));
                    if move_amount > 0 {
                        legs.push(ResolvedCounterLeg {
                            object: from_obj,
                            counter: *counter_kind,
                            direction: CounterDirection::Remove,
                            amount: move_amount,
                            cause: op_cause,
                        });
                        legs.push(ResolvedCounterLeg {
                            object: to_obj,
                            counter: *counter_kind,
                            direction: CounterDirection::Place,
                            amount: move_amount,
                            cause: op_cause,
                        });
                    }
                }
                None => {
                    let nonzero: Vec<(&str, u32)> = from_card
                        .counters
                        .iter()
                        .filter_map(|(name, &amount)| {
                            (amount > 0).then_some((name.as_str(), amount))
                        })
                        .collect();
                    if count.is_some() && nonzero.len() > 1 {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "move_counters with a bounded count across multiple counter kinds requires a player choice continuation",
                        ));
                    }
                    for (name, available) in nonzero {
                        let Some(counter_kind) = CounterKind::for_name(name) else {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                format!(
                                    "move_counters encountered unsupported counter kind '{name}'"
                                ),
                            ));
                        };
                        let move_amount = count.map_or(available, |n| available.min(n));
                        if move_amount > 0 {
                            legs.push(ResolvedCounterLeg {
                                object: from_obj,
                                counter: counter_kind,
                                direction: CounterDirection::Remove,
                                amount: move_amount,
                                cause: op_cause,
                            });
                            legs.push(ResolvedCounterLeg {
                                object: to_obj,
                                counter: counter_kind,
                                direction: CounterDirection::Place,
                                amount: move_amount,
                                cause: op_cause,
                            });
                        }
                    }
                }
            }
            if legs.is_empty() {
                return Ok(completed(false));
            }
            let prepared =
                host.events_prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
                    .map_err(|error| effect_error(entry, error))?;
            let receipts = host.events_commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!receipts.is_empty()));
        }
        Operation::CopyUntilEndOfTurn { scope, duration } => {
            return execute_copy_until_end_of_turn(host, state, catalog, entry, scope, *duration);
        }
        Operation::GrantNextUncounterable { scope } => {
            host.state_grant_next_uncounterable(state, entry.object.controller,*scope)
                .map_err(|error| effect_error(entry,error))?;
            return Ok(completed(true));
        }
        Operation::GrantCastBenefits { benefits } => {
            host.spell_grants_publish(state, catalog, entry, path, benefits)?;
            return Ok(completed(true));
        }
        Operation::GrantNextSpellCostReduction { grants } => {
            use np_card_program::artifacts::instruction::{
                NextSpellCostAmount, NextSpellCostDuration, SourceCostCharacteristic,
            };
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "grant_next_spell_cost_reduction requires artifact schema 6",
                ));
            }
            let actor = entry.object.controller;
            for grant in grants {
                grant.validate()?;
                let (generic_reduction, opponent_count) = match &grant.amount {
                    NextSpellCostAmount::Fixed { amount } => (Some(u32::from(*amount)), false),
                    NextSpellCostAmount::PublicQuery { query } => {
                                                let match_ctx = MatchContext {
                            controller: actor,
                            source: entry.object.source,
                        };
                        let mut count: u32 = 0;
                        for card in state.battlefield() {
                            if card.phased_out {
                                continue;
                            }
                            if let Some(facts) = host.layers_current_characteristics(state, catalog, card.reference())?
                                && host.layers_predicates_matches_with_state(
                                    state, catalog, card, &facts, query, match_ctx,
                                )
                            {
                                count = count.saturating_add(1);
                            }
                        }
                        (Some(count), false)
                    }
                    NextSpellCostAmount::SourceCharacteristic { characteristic } => {
                        use np_card_program::artifacts::EffectiveStat;
                        let characteristic = match characteristic {
                            SourceCostCharacteristic::Power => EffectiveStat::Power,
                            SourceCostCharacteristic::Toughness => EffectiveStat::Toughness,
                        };
                        let source = entry.object.source.ok_or_else(||
                            invalid_state("spell cost reduction has no bound source"))?;
                        let raw = if state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield) {
                            host.layers_read_source_stat(state, catalog, source, characteristic)?.unwrap_or(0)
                        } else {
                            host.events_departure(state, source)
                                .and_then(|receipt| host.events_departure_quantity(receipt, &np_rules_state_data::events::departures::QuantityDemand::SourceStat(characteristic)))
                                .ok_or_else(|| invalid_state(
                                    "spell cost reduction requires its exact source departure receipt"
                                ))?
                        };
                        (Some(raw.max(0) as u32), false)
                    }
                    NextSpellCostAmount::OpponentCount => (None, true),
                    NextSpellCostAmount::WithoutManaCost => (None, false),
                };
                let until_controller_next_turn =
                    grant.duration == NextSpellCostDuration::UntilNextTurn;
                host.state_grant_next_spell_cost(state, 
                        actor,
                        grant.predicate.clone(),
                        generic_reduction,
                        opponent_count,
                        grant.face_down_only,
                        grant.recurring,
                        until_controller_next_turn,
                    )
                    .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(true));
        }
        Operation::ReflexiveTrigger { .. } => {
            let applied = enqueue_reflexive_operation(host, state, catalog, entry, operation)?;
            return Ok(completed(applied));
        }
        Operation::MultiplyStats {
            target: mult_target,
            stat,
            factor,
            keywords,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "multiply_stats requires artifact schema 6",
                ));
            }
            let bound_target = match mult_target {
                np_card_program::artifacts::instruction::MultiplyStatsTarget::Target { .. } => {
                    Some(object_operand(target)?)
                }
                _ => None,
            };
            return Ok(completed(host.modifiers_multiply_stats(
                state,
                catalog,
                entry,
                mult_target,
                *stat,
                *factor,
                keywords,
                bound_target,
            )?));
        }
        Operation::SwitchAnnouncedCreatureStats => {
            let announced = host.bindings_bound_target_group(entry, 0)?;
            if announced != entry.object.targets.as_slice() {
                return Err(invalid_state("power/toughness switch lost its sole announced creature group"));
            }
            let mut recipients = Vec::with_capacity(announced.len());
            for slot in 0..announced.len() {
                if let Some(creature) = host.bindings_legal_target_object(state, catalog, entry, slot)? {
                    recipients.push(creature);
                }
            }
            return Ok(completed(host.layers_add_switch_pt_for_duration(
                state, catalog, &recipients, np_card_program::layer_spec::Duration::UntilEndOfTurn,
            )?));
        }
        Operation::SwitchPowerToughness { target, predicate } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "switch_power_toughness requires artifact schema 6",
                ));
            }
            let recipients: Vec<ObjectRef> = if let Some(slot) = target {
                let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(*slot))?
                else {
                    return Ok(completed(false));
                };
                let obj = object_operand(Some(bound))?;
                if state.object(obj).is_ok_and(|card| {
                    card.zone == Zone::Battlefield && !card.phased_out
                }) {
                    vec![obj]
                } else {
                    Vec::new()
                }
            } else if let Some(predicate) = predicate {
                let context = MatchContext {
                    controller: entry.object.controller,
                    source: entry.object.source,
                };
                let mut matched = Vec::new();
                for card in state.battlefield() {
                    if card.phased_out {
                        continue;
                    }
                    let obj = card.reference();
                    let Some(facts) = host.layers_current_characteristics(state, catalog, obj)
                        .map_err(|error| effect_error(entry, error))?
                    else {
                        continue;
                    };
                    if host.layers_predicates_matches_with_state(
                        state, catalog, card, &facts, predicate, context,
                    ) {
                        matched.push(obj);
                    }
                }
                matched
            } else {
                match host.bindings_live_battlefield_source(state, entry) {
                    Some(source) => vec![source],
                    None => Vec::new(),
                }
            };
            return Ok(completed(host.layers_add_switch_pt_for_duration(
                state,
                catalog,
                &recipients,
                np_card_program::layer_spec::Duration::UntilEndOfTurn,
            )?));
        }
        Operation::RequireBlockingThisCombat {
            blocker,
            untap_blocker,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "require_blocking_this_combat requires artifact schema 6",
                ));
            }
            let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(*blocker))?
            else {
                return Ok(completed(false));
            };
            let blocker_obj = object_operand(Some(bound))?;
            let Some(attacker) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let event_cause = cause(entry).filter(|id| id.0 > 0).ok_or_else(|| {
                invalid_state("require_blocking_this_combat lacks its authorized effect occurrence")
            })?;
            if host.events_event_at(state, event_cause).is_none() {
                return Err(invalid_state(
                    "require_blocking_this_combat lacks its authorized effect occurrence",
                ));
            }
            if blocker_obj == attacker {
                return Err(invalid_state(
                    "require_blocking_this_combat repeats or mismatches its exact subject",
                ));
            }
            let mut changed = false;
            if *untap_blocker {
                changed |= host.events_commit_ordinary_tap(
                    state,
                    catalog,
                    blocker_obj,
                    false,
                    np_rules_state_data::events::tap::CommittedTapCause::Effect,
                )
                .map_err(|error| effect_error(entry, error))?
                .is_some();
            }
            changed |= host.combat_require_blocking_this_combat(
                state,
                np_rules_state_data::combat::BlockingRequirement {
                    cause: event_cause,
                    member: 0,
                    attacker,
                    blocker: Some(blocker_obj),
                },
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::NinjutsuEntry => {
            let changed = host.actions_ninjutsu_execute_ninjutsu_entry(state, catalog, entry)?;
            return Ok(completed(changed));
        }
        Operation::BecomeBlocked { .. } => {
            return Ok(completed(host.combat_become_blocked_by_effect(
                state, catalog, object_operand(target)?, cause(entry),
            )?));
        }
        Operation::RemoveFromCombat {
            subject,
            untap_before,
            untap_after,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "remove_from_combat requires artifact schema 6",
                ));
            }
            return host.remove_from_combat_execute_ordered(state, catalog, entry, *subject, *untap_before, *untap_after);
        }
        Operation::LoseOnUnpaidUpkeep => {
            return Err(invalid_state("upkeep loss requires an authenticated declined mana request"));
        }
        Operation::LoseControllerAtGrantedEndStep => {
            if !host.events_granted_turn_loss_firing(state, entry) {
                return Err(invalid_state("granted-turn loss lost its exact fired delay"));
            }
            let seat = entry.object.controller;
                        if state.result().is_some() || !state.player(seat)?.in_game
                || host.layers_match_outcome_prohibited(state, catalog, seat, false)?
            {
                return Ok(completed(false));
            }
            return Ok(EffectProgress::Complete(InstructionOutcome::ControllerLoses));
        }
        Operation::LoseTargetPlayer => {
            let Some(Target::Player { seat }) = target else {
                return Err(invalid_state("loss effect requires its announced player"));
            };
                        if state.result().is_some() || !state.player(seat)?.in_game
                || host.layers_match_outcome_prohibited(state, catalog, seat, false)?
            {
                return Ok(completed(false));
            }
            return Ok(EffectProgress::Complete(InstructionOutcome::TargetLoses(seat)));
        }
        Operation::WinGame { .. } | Operation::WinOnAttackTotals => {
            let recipient = match operation {
                Operation::WinGame { recipient } => recipient,
                Operation::WinOnAttackTotals => {
                    if !host.attack_milestone_threshold_met(state, entry)? {
                        return Ok(completed(false));
                    }
                    &RecipientRef::Controller
                }
                _ => unreachable!(),
            };
            if catalog.schema_version() < 6 {
                return Err(invalid_state("win_game requires artifact schema 6"));
            }
            let recipients = host.bindings_bound_player_set(state, entry, recipient)?;
            let seat = match recipients.as_slice() {
                [] => return Ok(completed(false)),
                [seat] => *seat,
                _ => {
                    return Err(invalid_state(
                        "win_game requires a single live recipient",
                    ));
                }
            };
            if state.result().is_some() {
                return Ok(completed(false));
            }
                        if host.layers_match_outcome_prohibited(state, catalog, seat, true)? {
                return Ok(completed(false));
            }
            let result = GameResult::Winner(seat);
            host.state_set_result(state, result);
            host.events_reveal_foretold_cards(state, None).map_err(|error| effect_error(entry, error))?;
            host.actions_disguise_reveal_current(state, None)
                .map_err(|error| effect_error(entry, error))?;
            let kind = EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::GameEnded { result });
            match cause(entry) {
                Some(parent) => host.events_emit_caused(state, parent, kind),
                None => host.events_emit(state, kind),
            }
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::SetLifeTotal { recipient, value } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("set_life_total requires artifact schema 6"));
            }
            let recipients = host.bindings_bound_player_set(state, entry, recipient)?;
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            let mut losses = Vec::new();
            let mut gains = Vec::new();
            for &seat in &recipients {
                let current = state
                    .player(seat)
                    .map_err(|error| effect_error(entry, error))?
                    .life;
                let target_life =
                    evaluate_set_life_total_value(host, state, catalog, entry, seat, *value)?;
                i32::try_from(target_life)
                    .map_err(|_| invalid_state("set_life_total target overflow"))?;
                let delta = target_life
                    .checked_sub(i64::from(current))
                    .ok_or_else(|| invalid_state("set_life_total delta overflow"))?;
                i32::try_from(delta)
                    .map_err(|_| invalid_state("set_life_total delta overflow"))?;
                if delta < 0 {
                    let amount = u32::try_from(-delta)
                        .map_err(|_| invalid_state("set_life_total loss overflow"))?;
                    losses.push((seat, amount));
                } else if delta > 0 {
                    let amount = u32::try_from(delta)
                        .map_err(|_| invalid_state("set_life_total gain overflow"))?;
                    gains.push((seat, amount));
                }
            }
            if losses.is_empty() && gains.is_empty() {
                return Ok(completed(false));
            }
            let source = host.bindings_source_facts(state, catalog, entry)?;
            let event_cause = cause(entry);
            let mut gains_iter = gains.into_iter();
            let first_gain = match gains_iter.next() {
                Some((seat, amount)) => LifeGainPlan::Fixed { seat, amount },
                None => LifeGainPlan::None,
            };
            if !losses.is_empty() || !matches!(first_gain, LifeGainPlan::None) {
                host.events_apply_life_batch(
                    state,
                    catalog,
                    LifeBatch {
                        losses,
                        gain: first_gain,
                        source: source.clone(),
                        cause: event_cause,
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            }
            for (seat, amount) in gains_iter {
                host.events_apply_life_batch(
                    state,
                    catalog,
                    LifeBatch {
                        losses: Vec::new(),
                        gain: LifeGainPlan::Fixed { seat, amount },
                        source: source.clone(),
                        cause: event_cause,
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(true));
        }
        Operation::ExchangeLifeTotals { first, second } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "exchange_life_totals requires artifact schema 6",
                ));
            }
            let first_seats = host.bindings_bound_player_set(state, entry, first)?;
            let second_seats = host.bindings_bound_player_set(state, entry, second)?;
            if first_seats.len() != 1 || second_seats.len() != 1 {
                return Ok(completed(false));
            }
            let source = host.bindings_source_facts(state, catalog, entry)?;
            let event_cause = cause(entry);
            let exchanged = host.events_exchange_life_totals(
                state,
                catalog,
                first_seats[0],
                second_seats[0],
                source,
                event_cause,
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(exchanged));
        }
        Operation::ExchangeLifeAndSourceCharacteristic {
            recipient,
            characteristic,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "exchange_life_and_source_characteristic requires artifact schema 6",
                ));
            }
            let recipients = host.bindings_bound_player_set(state, entry, recipient)?;
            if recipients.len() != 1 {
                return Ok(completed(false));
            }
            let Some(source_ref) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(facts) = host.layers_current_characteristics(state, catalog, source_ref)
                .map_err(|error| effect_error(entry, error))?
            else {
                return Ok(completed(false));
            };
            if !facts.types.contains(&CardType::Creature) {
                return Ok(completed(false));
            }
            let char_value = match characteristic {
                SourceLifeExchangeCharacteristic::Power => facts.power,
                SourceLifeExchangeCharacteristic::Toughness => facts.toughness,
            };
            let Some(char_value) = char_value else {
                return Ok(completed(false));
            };
            let source = host.bindings_source_facts(state, catalog, entry)?;
            let event_cause = cause(entry);
            let Some(old_life) = host.events_exchange_life_with_value(
                state,
                catalog,
                recipients[0],
                char_value,
                source,
                event_cause,
            )
            .map_err(|error| effect_error(entry, error))?
            else {
                return Ok(completed(false));
            };
            let (base_power, base_toughness) = match characteristic {
                SourceLifeExchangeCharacteristic::Power => (Some(old_life), None),
                SourceLifeExchangeCharacteristic::Toughness => (None, Some(old_life)),
            };
            host.layers_set_base_characteristic_persistent(
                state,
                catalog,
                source_ref,
                base_power,
                base_toughness,
            )?;
            return Ok(completed(true));
        }
        Operation::Earthbend { target, amount } => {
            return host.earthbend_execute_earthbend(state, catalog, entry, *target, amount);
        }
        Operation::SiegeDefeatCast => {
            return Err(invalid_state("Siege defeat requires its committed trigger resolution"));
        }
    }
    Ok(completed(true))
}

pub fn evaluate_set_life_total_value(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    value: SetLifeTotalValue,
) -> Result<i64, Error> {
    match value {
        SetLifeTotalValue::Fixed(n) => Ok(i64::from(n)),
        SetLifeTotalValue::TwiceCurrent => {
            let current = state
                .player(seat)
                .map_err(|error| effect_error(entry, error))?
                .life;
            i64::from(current)
                .checked_mul(2)
                .ok_or_else(|| invalid_state("set_life_total twice_current overflow"))
        }
        SetLifeTotalValue::LowestActiveLife => state
            .live_seats()
            .map(|live| {
                state
                    .player(live)
                    .map(|player| i64::from(player.life))
                    .map_err(|error| effect_error(entry, error))
            })
            .collect::<Result<Vec<_>, _>>()?
            .into_iter()
            .min()
            .ok_or_else(|| invalid_state("set_life_total requires at least one live player")),
        SetLifeTotalValue::HighestActiveLife => state
            .live_seats()
            .map(|live| {
                state
                    .player(live)
                    .map(|player| i64::from(player.life))
                    .map_err(|error| effect_error(entry, error))
            })
            .collect::<Result<Vec<_>, _>>()?
            .into_iter()
            .max()
            .ok_or_else(|| invalid_state("set_life_total requires at least one live player")),
        SetLifeTotalValue::StartingLife => Ok(i64::from(state.config().starting_life)),
        SetLifeTotalValue::StartingLifeHalfRoundedUp => {
            Ok((i64::from(state.config().starting_life) + 1).div_euclid(2))
        }
        SetLifeTotalValue::ControlledCreaturesCount => {
            let mut count = 0i64;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                if host.layers_current_characteristics(state, catalog, card.reference())?.is_some_and(
                    |facts| facts.controller == seat && facts.has_type(CardType::Creature),
                ) {
                    count += 1;
                }
            }
            Ok(count)
        }
        SetLifeTotalValue::ControlledPermanentsCount => {
            let mut count = 0i64;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                if host.layers_current_characteristics(state, catalog, card.reference())?
                    .is_some_and(|facts| facts.controller == seat)
                {
                    count += 1;
                }
            }
            Ok(count)
        }
        SetLifeTotalValue::LibraryCount => i64::try_from(state.objects_in(seat, Zone::Library).len())
            .map_err(|_| invalid_state("set_life_total library count overflow")),
        SetLifeTotalValue::ControlledCreatureTotalToughness => {
            let mut total = 0i64;
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let Some(facts) = host.layers_current_characteristics(state, catalog, card.reference())?
                else {
                    continue;
                };
                if facts.controller == seat && facts.has_type(CardType::Creature) {
                    let toughness = facts.toughness
                        .ok_or_else(|| invalid_state("controlled creature lacks current toughness"))?;
                    total = total.checked_add(i64::from(toughness))
                        .ok_or_else(|| invalid_state("controlled creature toughness total overflow"))?;
                }
            }
            Ok(total)
        }
        SetLifeTotalValue::ControlledCreatureMaxToughness => {
            let mut max_toughness: Option<i32> = None;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                if let Some(facts) =
                    host.layers_current_characteristics(state, catalog, card.reference())?
                {
                    if facts.controller == seat && facts.has_type(CardType::Creature) {
                        if let Some(toughness) = facts.toughness {
                            max_toughness =
                                Some(max_toughness.map_or(toughness, |best| best.max(toughness)));
                        }
                    }
                }
            }
            Ok(i64::from(max_toughness.unwrap_or(0)))
        }
        SetLifeTotalValue::SourceChargeCounters => {
            let Some(source) = entry.object.source else {
                return Err(invalid_state(
                    "set_life_total source_charge_counters requires source provenance",
                ));
            };
            Ok(i64::from(source_charge_counters(host, state, source)))
        }
    }
}

pub fn source_charge_counters(host: &dyn EffectsDispatchHost, state: &State, source: ObjectRef) -> u32 {
    if let Ok(card) = state.object(source) {
        if card.zone == Zone::Battlefield && !card.phased_out {
            return card
                .counters
                .get(CounterKind::Charge.name())
                .copied()
                .unwrap_or(0);
        }
    }
    if let Some(counters_before) =
        host.events_departure(state, source).and_then(|receipt| receipt.counters_before())
    {
        return counters_before
            .get(CounterKind::Charge.name())
            .copied()
            .unwrap_or(0);
    }
    state
        .object_lki(source)
        .ok()
        .and_then(|lki| lki.counters.get(CounterKind::Charge.name()).copied())
        .unwrap_or(0)
}

pub fn resolve_connive_operands(host: &dyn EffectsDispatchHost, 
    state: &State,
    entry: &StackEntry,
    card: &ConniveCardRef,
    player: &ConnivePlayerRef,
) -> Result<Option<(ObjectRef, SeatId)>, Error> {
    let permanent = match card {
        ConniveCardRef::Source => {
            let Some(source) = entry.object.source else {
                return Ok(None);
            };
            source
        }
        ConniveCardRef::EquippedCombatDealer => host.connive_equipped_subject(state, entry)?.0,
        ConniveCardRef::Target { slot } => {
            let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(None);
            };
            object_operand(Some(bound))?
        }
    };
    let actor = match player {
        ConnivePlayerRef::SourceConniveController => {
            let Some(controller) = host.bindings_bound_object_controller(state, entry, permanent)? else { return Ok(None); };
            controller
        }
        ConnivePlayerRef::TargetCurrentController { slot } => {
            let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(None);
            };
            let object = object_operand(Some(bound))?;
            let Some(controller) = host.bindings_bound_object_controller(state, entry, object)? else {
                return Ok(None);
            };
            controller
        }
    };
    if !state.player(actor).is_ok_and(|seat| seat.in_game) {
        return Ok(None);
    }
    Ok(Some((permanent, actor)))
}

