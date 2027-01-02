//! Extracted verbatim from `rules-runtime/src/game/effects.rs`.
#[allow(unused_imports)]
use crate::ext_prelude::*;

pub fn finish_damage(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            host.events_commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            Ok(EffectProgress::Complete(InstructionOutcome::Applied))
        }
        DamageProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Damage { continuation },
        )),
    }
}

pub fn ensure_supported_public_zone_followup(
    catalog: &Catalog,
    followup: &PublicZoneFollowup,
) -> Result<(), Error> {
    if let PublicZoneFollowupAction::CreateTokenPerCard { token, .. } = &followup.action
        && catalog.token(token).is_none()
    {
        return Err(invalid_artifact(format!(
            "move_public_zone_set followup token '{token}' is not registered in catalog"
        )));
    }
    Ok(())
}

pub fn apply_public_zone_followup(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &PublicZoneSelection,
    followup: &PublicZoneFollowup,
    arrivals: &[ZoneArrival],
) -> Result<EffectProgress, Error> {
    ensure_supported_public_zone_followup(catalog, followup)?;
    let expected_destination = selection.destination();
    let default_predicate = ObjectPredicate {
        zones: vec![expected_destination],
        ..ObjectPredicate::default()
    };
    let mut effective_predicate = followup.predicate.clone();
    effective_predicate.zones = vec![expected_destination];
    let match_all = effective_predicate == default_predicate;
    let context = MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    };
    let mut matched = 0u32;
    for arrival in arrivals {
        if arrival.destination != expected_destination {
            continue;
        }
        let qualifies = if match_all {
            true
        } else {
            host.layers_current_characteristics(state, catalog, arrival.object)?
                .is_some_and(|facts| host.layers_matches(&facts, &effective_predicate, context))
        };
        if qualifies {
            matched = matched
                .checked_add(1)
                .ok_or_else(|| invalid_state("public zone move followup count overflow"))?;
        }
    }
    if matched == 0 {
        return Ok(completed(!arrivals.is_empty()));
    }
    match &followup.action {
        PublicZoneFollowupAction::GrantHasteToArrivals => {
            let subjects: Vec<ObjectRef> = arrivals.iter()
                .filter(|arrival| arrival.destination == Zone::Battlefield)
                .map(|arrival| arrival.object).collect();
            host.layers_add_until_end_of_turn_set(state, catalog, &subjects, np_card_program::layer_spec::Modifier {
                keywords: vec![Keyword::Haste], ..Default::default()
            })?;
            Ok(completed(!subjects.is_empty()))
        }
        PublicZoneFollowupAction::GainLifePerCard { amount_per_card } => {
            let amount = matched
                .checked_mul(*amount_per_card)
                .ok_or_else(|| invalid_state("public zone move followup life gain overflow"))?;
            host.events_apply_life_batch(
                state,
                catalog,
                LifeBatch {
                    losses: Vec::new(),
                    gain: LifeGainPlan::Fixed {
                        seat: entry.object.controller,
                        amount,
                    },
                    source: host.bindings_source_facts(state, catalog, entry)?,
                    cause: cause(entry),
                },
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        PublicZoneFollowupAction::AddSourceCountersPerCard {
            counter,
            amount_per_card,
        } => {
            let total = matched
                .checked_mul(*amount_per_card)
                .ok_or_else(|| invalid_state("public zone move followup counter overflow"))?;
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(!arrivals.is_empty()));
            };
            place_counters(host, state, catalog, entry, source, *counter, total)?;
            Ok(completed(true))
        }
        PublicZoneFollowupAction::CreateTokenPerCard {
            token,
            quantity_per_card,
        } => {
            let total = matched
                .checked_mul(*quantity_per_card)
                .ok_or_else(|| invalid_state("public zone move followup token count overflow"))?;
            match create_token_for(host, 
                state, catalog, entry, token, total, None, false, false, None,
            )? {
                EffectProgress::Complete(_) => Ok(completed(true)),
                other => Ok(other),
            }
        }
        PublicZoneFollowupAction::LoseLifeEachOpponentPerCard { amount_per_card } => {
            let amount = matched
                .checked_mul(*amount_per_card)
                .ok_or_else(|| invalid_state("public zone move followup life loss overflow"))?;
            let actor = entry.object.controller;
            let losses: Vec<(SeatId, u32)> = host.scheduler_apnap_order(state)
                .into_iter()
                .filter(|seat| *seat != actor)
                .map(|seat| (seat, amount))
                .collect();
            if losses.is_empty() {
                return Ok(completed(!arrivals.is_empty()));
            }
            let source = host.bindings_source_facts(state, catalog, entry)?;
            host.events_lose_life_batch(state, catalog, &losses, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
    }
}

pub fn ensure_supported_destroy_all_followup(
    catalog: &Catalog,
    followup: &DestroyAllFollowup,
) -> Result<(), Error> {
    match followup {
        DestroyAllFollowup::GainLifePerDestroyed { .. }
        | DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness
        | DestroyAllFollowup::LoseLifePerDestroyed { .. }
        | DestroyAllFollowup::DrawPerDestroyed { .. }
        | DestroyAllFollowup::AddSourceCountersPerDestroyed { .. }
        | DestroyAllFollowup::DeadlyTempestLifeLoss => Ok(()),
        DestroyAllFollowup::CreateTokenPerDestroyed { token, .. } => {
            if catalog.token(token).is_none() {
                return Err(invalid_artifact(format!(
                    "destroy_all_with_followup token '{token}' is not registered in catalog"
                )));
            }
            Ok(())
        }
        DestroyAllFollowup::CullingRitualMana => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "destroy_all_with_followup culling_ritual_mana requires a held sweep mana-choice continuation",
        )),
        DestroyAllFollowup::SeedsOfInnocenceLife => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "destroy_all_with_followup seeds_of_innocence_life requires indestructible-inclusive binding and multi-seat life gain batch",
        )),
        DestroyAllFollowup::NecromanticSelectionReturn => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "destroy_all_with_followup necromantic_selection_return requires held graveyard return continuation and resolved-spell exile hook",
        )),
    }
}

pub fn scoped_destroy_all_subjects(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: &[np_rules_state_data::events::destruction_regeneration::DestructionProposal],
    scope: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let matches: std::collections::BTreeSet<ObjectRef> =
        host.layers_select_battlefield(state, catalog, scope, match_context(entry))?
            .into_iter()
            .collect();
    Ok(proposals
        .iter()
        .map(|proposal| proposal.subject)
        .filter(|subject| matches.contains(subject))
        .collect())
}

pub fn paid_verse_limit(host: &dyn EffectsDispatchHost, state: &State, entry: &StackEntry) -> Result<u16, Error> {
    use np_card_program::artifacts::cost::CostSlotId;
    let paid = entry.paid_cost.as_ref().ok_or_else(|| invalid_state("verse activation lacks payment"))?;
    let source = paid.source_payment.as_ref().ok_or_else(|| invalid_state("verse activation lacks source departure"))?;
    if entry.object.kind != np_rules_state_data::scheduler::StackKind::ActivatedAbility
        || entry.object.source != Some(paid.announced_source)
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || source.object != paid.announced_source || source.slot != CostSlotId::SOURCE
        || source.occurrence != 0 || source.tap_paid
    {
        return Err(invalid_state("verse source payment differs from the resolving ability"));
    }
    let receipt = host.events_paid_departure(
        state, source.object, source.departure_event, paid.payer, &paid.ability,
        CostSlotId::SOURCE, np_rules_state_data::events::departures::PaidDepartureKind::Sacrifice,
    ).map_err(|error| effect_error(entry, error))?;
    let counters = receipt.counters_before().ok_or_else(|| invalid_state("missing pre-sacrifice counters"))?;
    Ok(u16::try_from(counters.get("verse").copied().unwrap_or(0)).unwrap_or(u16::MAX))
}

pub fn verse_destruction_proposals(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    regeneration: np_card_program::artifacts::recipient::RegenerationPolicy,
) -> Result<Option<Vec<np_rules_state_data::events::destruction_regeneration::DestructionProposal>>, Error> {
    use np_card_program::artifacts::action_targets::TargetCount;
    let Some(ability) = resolution_ability(host, catalog, entry)? else { return Ok(None) };
    let [group] = ability.target_groups.as_slice() else { return Ok(None) };
    if group.count != TargetCount::UpToSourceVerse {
        return Ok(None);
    }
    let declared = host.bindings_bound_target_group(entry, 0)?;
    if declared.len() > usize::from(paid_verse_limit(host, state, entry)?)
        || declared.len() != entry.object.targets.len()
        || declared.iter().collect::<std::collections::BTreeSet<_>>().len() != declared.len()
    {
        return Err(invalid_state("invalid paid verse target group"));
    }
    let mut proposals = Vec::new();
    for target in declared {
        if !host.actions_target_is_legal(state, catalog, host.bindings_target_context(entry),
            &group.requirement, target)?
        {
            continue;
        }
        let Target::Object { object } = *target else { return Err(invalid_state("verse target is not an object")) };
        if host.layers_current_characteristics(state, catalog, object)?
            .is_some_and(|facts| !facts.has_keyword(Keyword::Indestructible))
        {
            proposals.push(np_rules_state_data::events::destruction_regeneration::DestructionProposal {
                subject: object, cause:np_rules_state_data::events::destruction_regeneration::DestructionCause::Effect {event:cause(entry)}, regeneration,
            });
        }
    }
    Ok(Some(proposals))
}

pub fn sweep_proposals(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<Vec<np_rules_state_data::events::destruction_regeneration::DestructionProposal>, Error> {
    use np_card_program::artifacts::instruction::SweepManaValue;
    use np_card_program::artifacts::object_predicate::ManaValueFilter;
    use np_card_program::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    let (predicate, bound) = match operation {
        Operation::ChoosePublicObject { choice }
            if matches!(choice, np_card_program::artifacts::instruction::PublicObjectChoice::GreatestPowerDestroyEachOpponent | np_card_program::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy) => {
            return host.public_object_choice_destruction_proposals(state, catalog, entry, *choice);
        }
        Operation::DestroyCreatureIf { target, condition } => {
            return host.conditional_destruction_proposals(state, catalog, entry, *target, *condition);
        }
        Operation::DestroyEventObject { ref_kind, regeneration } => {
            let subject = resolve_live_event_object(host, state, entry, *ref_kind, "destroy_event_object")?;
            return Ok(subject.into_iter().map(|subject| np_rules_state_data::events::destruction_regeneration::DestructionProposal {
                subject,
                cause: np_rules_state_data::events::destruction_regeneration::DestructionCause::Effect { event: cause(entry) },
                regeneration: *regeneration,
            }).collect());
        }
        Operation::DestroyForControllerTokens { .. } => {
            return sweep_proposals(host, state, catalog, entry, &Operation::DestroyTargets {
                targets: vec![], regeneration: RegenerationPolicy::Allowed, announced_target_count: true,
            });
        }
        Operation::DestroyTargets {
            targets,
            regeneration,
            announced_target_count,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "destroy_targets with announced_target_count requires artifact schema 6",
                ));
            }
            if *announced_target_count && targets.is_empty()
                && let Some(proposals) = verse_destruction_proposals(host, state, catalog, entry, *regeneration)?
            {
                return Ok(proposals);
            }
            let slots: Vec<usize> = if *announced_target_count && targets.is_empty() {
                (0..entry.object.targets.len()).collect()
            } else {
                targets.iter().map(|&slot| usize::from(slot)).collect()
            };
            let mut seen = std::collections::BTreeSet::new();
            let mut proposals = Vec::new();
            let op_cause = cause(entry);
            for slot_index in slots {
                let Some(obj) = host.bindings_legal_target_object(state, catalog, entry, slot_index)? else {
                    continue;
                };
                let Ok(card) = state.object(obj) else {
                    continue;
                };
                if card.zone != Zone::Battlefield || card.phased_out || !seen.insert(obj) {
                    continue;
                }
                let Some(facts) = host.layers_current_characteristics(state, catalog, obj)? else {
                    continue;
                };
                if facts.zone != Zone::Battlefield || facts.has_keyword(Keyword::Indestructible) {
                    continue;
                }
                proposals.push(np_rules_state_data::events::destruction_regeneration::DestructionProposal {
                    subject: obj,
                    cause: np_rules_state_data::events::destruction_regeneration::DestructionCause::Effect { event: op_cause },
                    regeneration: *regeneration,
                });
            }
            return Ok(proposals);
        }
        Operation::DestroyAttachedSet { scope } =>
            return attached_destruction_proposals(host, state, catalog, entry, *scope),
        Operation::DestroyByManaValue { predicate, bound } => (predicate, *bound),
        _ => return Err(invalid_state("destruction lost its authored set")),
    };
    let value = if let SweepManaValue::SourceCounter { counter, .. } = bound {
        let source = entry.object.source.ok_or_else(|| invalid_state("counter sweep lacks its source"))?;
        if let Ok(card) = state.object(source)
            && card.zone == Zone::Battlefield
        {
            card.counters.get(host.events_counter_name(counter)).copied().unwrap_or(0)
        } else {
            let receipt = host.events_departure(state, source)
                .filter(|receipt| receipt.before.origin == Zone::Battlefield)
                .ok_or_else(|| invalid_state("counter sweep lacks its source departure"))?;
            receipt.counters_before()
                .ok_or_else(|| invalid_state("counter sweep lacks the pre-departure counters"))?
                .get(host.events_counter_name(counter)).copied().unwrap_or(0)
        }
    } else if bound == SweepManaValue::CastSpell {
        host.amounts_committed_cast_mana_value(state, entry)?
    } else if bound == SweepManaValue::AtMostPaidX
        && (entry.object.kind == np_rules_state_data::scheduler::StackKind::Spell
            || entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .is_some_and(|ability| host.admission_is_fixed_discard_x_activation(
                    ability, 1, ManaColor::Red)))
    {
        host.bindings_paid_announced_x(state, catalog, entry)?
    } else {
        let paid = entry.paid_cost.as_ref().ok_or_else(|| invalid_state("missing sweep payment"))?;
        let cost = paid.source_payment.ok_or_else(|| invalid_state("missing source sacrifice"))?;
        if Some(cost.object) != entry.object.source || cost.object != paid.announced_source
            || paid.payer != entry.object.controller
            || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        {
            return Err(invalid_state("mana value sweep changed its paid source"));
        }
        let receipt = host.events_paid_departure(state, cost.object, cost.departure_event,
            paid.payer, &paid.ability, cost.slot, np_rules_state_data::events::departures::PaidDepartureKind::Sacrifice)
            .map_err(|error| effect_error(entry, error))?;
        if receipt.before.origin != Zone::Battlefield {
            return Err(invalid_state("mana value sweep lost its battlefield source"));
        }
        match bound {
            SweepManaValue::ChargeCounters | SweepManaValue::FuseCounters => {
                let counter = if bound == SweepManaValue::ChargeCounters {
                    CounterKind::Charge
                } else {
                    CounterKind::Fuse
                };
                receipt.counters_before()
                    .ok_or_else(|| invalid_state("missing pre-sacrifice counter snapshot"))?
                    .get(host.events_counter_name(counter)).copied().unwrap_or(0)
            }
            SweepManaValue::EqualPaidX | SweepManaValue::AtMostPaidX =>
                host.bindings_paid_announced_x(state, catalog, entry)?,
            SweepManaValue::CastSpell | SweepManaValue::SourceCounter { .. } =>
                return Err(invalid_state("unpaid sweep has no payment")),
        }
    };
    let mut predicate = predicate.clone();
    predicate.mana_value = Some(if bound == SweepManaValue::AtMostPaidX {
        ManaValueFilter::AtMost(value)
    } else {
        ManaValueFilter::Equal(value)
    });
    let batch = DestructionBatch {
        recipients: RecipientRef::Battlefield { predicate },
        regeneration: match bound {
            SweepManaValue::SourceCounter { regeneration, .. } => regeneration,
            _ => RegenerationPolicy::Allowed,
        },
    };
    host.batch_destruction_event_proposals(state, catalog, entry, &batch, cause(entry))
}

pub fn attached_destruction_proposals(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: np_card_program::artifacts::instruction::AttachedDestructionScope,
) -> Result<Vec<np_rules_state_data::events::destruction_regeneration::DestructionProposal>, Error> {
    use np_card_program::artifacts::instruction::AttachedDestructionScope as Scope;
    use np_card_program::artifacts::recipient::RegenerationPolicy;
    use np_rules_state_data::state::AttachmentTarget;
    let mut hosts = std::collections::BTreeSet::new();
    if scope == Scope::CreaturesAndAttached {
        for card in state.battlefield().filter(|card| !card.phased_out) {
            if host.layers_current_characteristics(state, catalog, card.reference())?
                .is_some_and(|facts| facts.has_type(CardType::Creature))
            {
                hosts.insert(card.reference());
            }
        }
    } else if let Some(Target::Object { object }) = host.bindings_current_bound_target(state, entry, 0)? {
        hosts.insert(object);
    }
    let mut proposals = Vec::new();
    // Select against one snapshot, including attachments of indestructible hosts.
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let subject = card.reference();
        let destroy_host = matches!(scope, Scope::CreaturesAndAttached | Scope::FlyingCreatureAndEquipment)
            && hosts.contains(&subject);
        if !destroy_host && !matches!(card.attached_to,
            Some(AttachmentTarget::Object(host)) if hosts.contains(&host))
        {
            continue;
        }
        let facts = host.layers_current_characteristics(state, catalog, subject)?
            .ok_or_else(|| invalid_state("attachment destruction lost public characteristics"))?;
        let has = |subtype: &str| facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case(subtype));
        let selected = destroy_host || match scope {
            Scope::EquipmentOnCreature | Scope::FlyingCreatureAndEquipment => has("equipment"),
            Scope::AurasOnLand => has("aura"),
            Scope::AurasEquipmentOnCreature => has("aura") || has("equipment"),
            Scope::CreaturesAndAttached => true,
        };
        if selected && !facts.has_keyword(Keyword::Indestructible) {
            proposals.push(np_rules_state_data::events::destruction_regeneration::DestructionProposal {
                subject,
                cause: np_rules_state_data::events::destruction_regeneration::DestructionCause::Effect { event: cause(entry) },
                regeneration: RegenerationPolicy::Allowed,
            });
        }
    }
    Ok(proposals)
}

pub fn finish_sweep_destruction(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    progress: DestructionProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        DestructionProgress::Awaiting(continuation) => Ok(pending_effect(
            entry, PendingInstruction::DestroyAllReplacement { continuation, path: path.clone() },
        )),
        DestructionProgress::Complete(draft) => {
            if entry.reflexive_body.is_empty()
                && let Operation::DestroyForControllerTokens { token, destroyed_only, graveyard_only } =
                    host.path_operation_at(catalog, entry, path)?
            {
                let proposals = sweep_proposals(host, state, catalog, entry, &Operation::DestroyTargets {
                    targets: vec![], regeneration: np_card_program::artifacts::recipient::RegenerationPolicy::Allowed,
                    announced_target_count: true,
                })?;
                let controllers = proposals.iter().map(|proposal| {
                    Ok((proposal.subject, state.object(proposal.subject)?.controller))
                }).collect::<Result<std::collections::BTreeMap<_, _>, Error>>()?;
                let (_arrivals, outcome) = host.draft_commit_destruction_with_demands(draft, state, catalog,
                    host.zone_results_departure_demands(catalog, entry, Some(path))?)
                    .map_err(|error| effect_error(entry, error))?;
                let seats = if *destroyed_only {
                    host.draft_destroyed_matching_proposals(&outcome, &proposals).iter()
                        .filter(|arrival| !*graveyard_only || arrival.destination == Zone::Graveyard)
                        .map(|arrival| controllers.get(&arrival.previous).copied()
                            .ok_or_else(|| invalid_state("lost destroyed creature's controller")))
                        .collect::<Result<Vec<_>, _>>()?
                } else {
                    controllers.into_values().collect()
                };
                return host.tokens_create_for_controllers(state, catalog, entry, token, seats);
            }
            let (arrivals, _outcome) = host.draft_commit_destruction_with_demands(draft, state, catalog,
                host.zone_results_departure_demands(catalog, entry, Some(path))?)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!arrivals.is_empty()))
        }
    }
}

pub fn execute_destroy_all_with_followup(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    batch: &np_card_program::artifacts::recipient::DestructionBatch,
    scope: &ObjectPredicate,
    followup: &DestroyAllFollowup,
) -> Result<EffectProgress, Error> {
    followup.validate()?;
    ensure_supported_destroy_all_followup(catalog, followup)?;
    let proposals =
        host.batch_destruction_event_proposals(state, catalog, entry, batch, cause(entry))?;
    if proposals.is_empty() {
        return Ok(completed(false));
    }
    let scoped = scoped_destroy_all_subjects(host, state, catalog, entry, &proposals, scope)?;
    let progress =
        host.events_prepare_destruction_progress(state, catalog, proposals.clone(), Vec::new())
            .map_err(|error| effect_error(entry, error))?;
    finish_destroy_all_with_followup(host, 
        state, catalog, entry, path, proposals, scoped, followup, progress,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn finish_destroy_all_with_followup(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    proposals: Vec<np_rules_state_data::events::destruction_regeneration::DestructionProposal>,
    scoped: Vec<ObjectRef>,
    followup: &DestroyAllFollowup,
    progress: DestructionProgress,
) -> Result<EffectProgress, Error> {
    let draft = match progress {
        DestructionProgress::Complete(draft) => draft,
        DestructionProgress::Awaiting(continuation) => {
            return Ok(pending_effect(
                entry,
                PendingInstruction::DestroyAllReplacement {
                    continuation,
                    path: path.clone(),
                },
            ));
        }
    };
    let mut demands = host.zone_results_departure_demands(catalog, entry, Some(path))?;
    if matches!(followup, DestroyAllFollowup::DeadlyTempestLifeLoss
        | DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness)
    {
        for proposal in &proposals {
            demands.entry(proposal.subject).or_default().effective = true;
        }
    }
    let (_arrivals, outcome) = host.draft_commit_destruction_with_demands(draft, state, catalog, demands)
        .map_err(|error| effect_error(entry, error))?;
    let destroyed = host.draft_destroyed_matching_proposals(&outcome, &proposals);
    let destroyed_any = !destroyed.is_empty();
    let scoped_set: std::collections::BTreeSet<ObjectRef> = scoped.into_iter().collect();
    let counted: Vec<ZoneArrival> = destroyed
        .into_iter()
        .filter(|arrival| scoped_set.contains(&arrival.previous))
        .collect();
    if counted.is_empty() {
        return Ok(completed(destroyed_any));
    }
    match followup {
        DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness => {
            let [arrival] = counted.as_slice() else {
                return Err(invalid_state("destruction toughness requires a single committed target"));
            };
            let receipt = host.events_departure(state, arrival.previous)
                .filter(|receipt| receipt.event == arrival.event)
                .and_then(np_rules_state_data::events::DepartureReceipt::effective)
                .ok_or_else(|| invalid_state("destruction toughness lacks its departure facts"))?;
            let amount = receipt.toughness
                .and_then(|value| u32::try_from(value).ok()).unwrap_or(0);
            if amount == 0 { return Ok(completed(destroyed_any)); }
            let source = host.bindings_source_facts(state, catalog, entry)?;
            host.events_apply_life_batch(state, catalog, LifeBatch {
                losses: Vec::new(),
                gain: LifeGainPlan::Fixed { seat: entry.object.controller, amount },
                source,
                cause: cause(entry),
            }).map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::GainLifePerDestroyed { multiplier } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let amount = count
                .checked_mul(*multiplier)
                .ok_or_else(|| invalid_state("destroy-all life gain overflow"))?;
            if amount == 0 {
                return Ok(completed(destroyed_any));
            }
            host.events_apply_life_batch(
                state,
                catalog,
                LifeBatch {
                    losses: Vec::new(),
                    gain: LifeGainPlan::Fixed {
                        seat: entry.object.controller,
                        amount,
                    },
                    source: host.bindings_source_facts(state, catalog, entry)?,
                    cause: cause(entry),
                },
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::LoseLifePerDestroyed { multiplier } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let amount = count.checked_mul(*multiplier)
                .ok_or_else(|| invalid_state("destroy-all life loss overflow"))?;
            let source = host.bindings_source_facts(state, catalog, entry)?;
            host.events_lose_life_batch(
                state, catalog, &[(entry.object.controller, amount)], source, cause(entry),
            ).map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::DrawPerDestroyed { amount } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let total = count
                .checked_mul(*amount)
                .ok_or_else(|| invalid_state("destroy-all draw count overflow"))?;
            if total == 0 {
                return Ok(completed(destroyed_any));
            }
            if catalog.schema_version() >= 5 {
                let progress =
                    host.draws_start(state, catalog, entry, entry.object.controller, total)?;
                if matches!(progress, EffectProgress::Pending(_)) {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "destroy_all_with_followup does not yet support interactive draw-replacement continuations",
                    ));
                }
                Ok(progress)
            } else {
                publish_draws_to(host, state, catalog, entry, entry.object.controller, total)?;
                Ok(completed(true))
            }
        }
        DestroyAllFollowup::AddSourceCountersPerDestroyed { counter, amount } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let total = count
                .checked_mul(*amount)
                .ok_or_else(|| invalid_state("destroy-all counter count overflow"))?;
            if total == 0 {
                return Ok(completed(destroyed_any));
            }
            let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(completed(destroyed_any));
            };
            place_counters(host, state, catalog, entry, source, *counter, total)?;
            Ok(completed(true))
        }
        DestroyAllFollowup::CreateTokenPerDestroyed { token, tapped } => {
            let total = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            match create_token_for(host, 
                state, catalog, entry, token, total, None, *tapped, false, None,
            )? {
                EffectProgress::Complete(_) => Ok(completed(true)),
                other => Ok(other),
            }
        }
        DestroyAllFollowup::DeadlyTempestLifeLoss => {
            let mut by_seat = std::collections::BTreeMap::<SeatId, u32>::new();
            for arrival in &counted {
                let controller = host.events_departure(state, arrival.previous)
                    .and_then(|receipt| receipt.effective())
                    .ok_or_else(|| {
                        invalid_state(
                            "destroy-all per-controller loss lacks retained pre-departure facts",
                        )
                    })?
                    .controller;
                let slot = by_seat.entry(controller).or_default();
                *slot = slot
                    .checked_add(1)
                    .ok_or_else(|| invalid_state("destroy-all per-controller loss overflow"))?;
            }
            let losses: Vec<(SeatId, u32)> = host.scheduler_apnap_order(state)
                .into_iter()
                .filter_map(|seat| {
                    let amount = *by_seat.get(&seat)?;
                    (amount > 0).then_some((seat, amount))
                })
                .collect();
            if losses.is_empty() {
                return Ok(completed(destroyed_any));
            }
            let source = host.bindings_source_facts(state, catalog, entry)?;
            host.events_lose_life_batch(state, catalog, &losses, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::CullingRitualMana
        | DestroyAllFollowup::SeedsOfInnocenceLife
        | DestroyAllFollowup::NecromanticSelectionReturn => {
            ensure_supported_destroy_all_followup(catalog, followup)?;
            unreachable!()
        }
    }
}


pub fn publish_draws_to(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    amount: u32,
) -> Result<(), Error> {
    for _ in 0..amount {
        if host.state_draw(state, actor, 1)
            .map_err(|error| effect_error(entry, error))?
            .is_empty()
        {
            break;
        }
        host.events_publish_committed_draw(state, catalog, actor, DrawMode::DuringPlay)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

pub fn movement_proposals(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<Vec<ZoneProposal>, Error> {
    if let Operation::ReturnGraveyardAuraAttached { minimum_mana_value } = operation {
        return host.graveyard_aura_proposals(state, catalog, entry, *minimum_mana_value);
    }
    if matches!(operation, Operation::ReanimateAttachmentDeparture { transformed: true, .. }) {
        return host.attached_permanent_transformed_aura_return_proposals(state, catalog, entry);
    }
    if matches!(operation, Operation::ReanimateContextCardLki { .. } | Operation::ReanimateAttachmentDeparture { transformed: false, .. }) {
        return host.death_returns_proposals(state, catalog, entry, operation);
    }
    if let Operation::ReanimateOwnCreatureWithRider { rider } = operation {
        return host.reanimation_riders_proposals(state, catalog, entry, *rider);
    }
    if matches!(operation, Operation::ReanimateSmallGraveyardCreaturesThenCounter) {
        let count = single_declared_target_group_len(host, entry)?
            .filter(|count| *count <= 2)
            .ok_or_else(|| invalid_state("upkeep return lost its single up-to-two graveyard group"))?;
        let mut proposals = Vec::new();
        for slot in 0..count {
            let Some(object) = host.bindings_legal_bound_object(state, catalog, entry, slot)? else {
                continue;
            };
            host.state_validate_reanimate_target(state, catalog, object)
                .map_err(|error| effect_error(entry, error))?;
            if state.object(object).map_err(invalid_state)?.owner != entry.object.controller {
                return Err(invalid_state("upkeep return changed its owned graveyard target"));
            }
            proposals.push(ZoneProposal::for_object(
                state, object, Zone::Battlefield, Some(entry.object.controller),
            ).map_err(|error| effect_error(entry, error))?);
        }
        return Ok(proposals);
    }
    if matches!(operation, Operation::ReanimateObservedDeathWithForm { .. }) {
        return host.death_combat_observed_death_return(state, entry);
    }
    if matches!(operation, Operation::ReanimateOpposingGraveyardCohort) {
        let group = np_card_program::artifacts::action_targets::TargetGroup::opposing_graveyard_creatures_per_owner();
        return host.zone_results_retained_player_moves(state, catalog, entry, &group, Zone::Battlefield);
    }
    if let Operation::ReanimateWithForm { target, .. } = operation {
        let slot = usize::from(*target);
        if host.bindings_current_bound_target(state, entry, slot)?.is_none() {
            return Ok(Vec::new());
        }
        let Some(object) = host.bindings_legal_bound_object(state, catalog, entry, slot)? else {
            return Ok(Vec::new());
        };
        host.state_validate_reanimate_target(state, catalog, object).map_err(|error| effect_error(entry, error))?;
        return Ok(vec![ZoneProposal::for_object(state, object, Zone::Battlefield, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::ReanimateTargetToOwner { target } = operation {
        let Some(object) = host.bindings_legal_bound_object(state, catalog, entry, usize::from(*target))?
        else {
            return Ok(Vec::new());
        };
        host.state_validate_reanimate_target(state, catalog, object)
            .map_err(|error| effect_error(entry, error))?;
        let owner = state.object(object).map_err(invalid_state)?.owner;
        return Ok(vec![ZoneProposal::for_object(state, object, Zone::Battlefield, Some(owner))
            .map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::ChoosePublicObject { choice } = operation {
        return host.public_object_choice_zone_proposals(state, catalog, entry, *choice);
    }
    if matches!(operation, Operation::ReanimateAfterMill | Operation::BounceForPowerCounters) {
        return host.choose_option_chosen_movement(state, catalog, entry, matches!(operation, Operation::BounceForPowerCounters));
    }
    if let Operation::Library { instruction: LibraryInstruction::RevealThroughLand { damaged_player } } = operation {
        return match host.reveal_until_prefix_plan(state,catalog,entry,*damaged_player)? {
            PrefixPlan::Ready(proposals) => Ok(proposals),
            PrefixPlan::Order(..) => Err(invalid_state("graveyard orders are incomplete")),
        };
    }
    if let Operation::ApplyDelayedReferredObject { action } = operation {
        use np_card_program::artifacts::instruction::DelayedFixedObjectAction as Action;
        if *action == Action::SacrificeCreatedTokenGroup {
            let referred = host.events_created_token_group_firing(state, entry)
                .ok_or_else(|| invalid_state("created token sacrifice lacks its exact fired group"))?;
            return referred.iter().copied().filter(|object| state.object(*object).is_ok_and(|card|
                card.zone == Zone::Battlefield && !card.phased_out && card.kind == np_rules_state_data::state::ObjectKind::Token
                    && card.controller == entry.object.controller))
                .map(|object| ZoneProposal::for_object(state, object, Zone::Graveyard, None))
                .collect::<Result<Vec<_>, _>>().map_err(|error| effect_error(entry, error));
        }
        if host.delayed_schedule_is_reanimation_departure(catalog, entry) {
            return host.delayed_schedule_reanimation_departure_proposals(state, catalog, entry, *action);
        }
        let destination = match action {
            Action::ReturnDeathArrivalToOwnerHand => Zone::Hand,
            Action::ReturnSacrificeArrivalToOwnerBattlefield
            | Action::ReturnDeathArrivalToOwnerBattlefield => Zone::Battlefield,
            Action::ReturnWhileSourcePresent => {
                if host.bindings_live_battlefield_source(state, entry).is_none() {
                    return Ok(vec![]);
                }
                Zone::Battlefield
            }
            _ => return Err(invalid_state("unexpected delayed movement")),
        };
        let np_rules_state_data::events::occurrences::TriggerContext::Delayed { event } = entry.trigger_context else {
            return Err(invalid_state("delayed graveyard return has no firing event"));
        };
        let Some(EventKind::DelayedTriggerFired { referred, controller, .. }) =
            host.events_event_at(state, event).map(|row| &row.kind)
        else { return Err(invalid_state("missing delayed graveyard return event")); };
        let [object] = referred.as_slice() else {
            return Err(invalid_state("delayed graveyard return needs one referred card"));
        };
        if entry.object.controller != *controller || entry.object.kind != StackKind::TriggeredAbility
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(invalid_state("delayed graveyard return changed its binding"));
        }
        let Ok(card) = state.object(*object) else { return Ok(vec![]); };
        if card.zone != Zone::Graveyard || card.physical.is_none()
            || !state.player(card.owner).is_ok_and(|p| p.in_game)
            || (destination == Zone::Battlefield
                && !host.state_can_return_departed_permanent(state, catalog, *object, Zone::Graveyard))
        {
            return Ok(vec![]);
        }
        if matches!(action, Action::ReturnWhileSourcePresent) && card.owner != entry.object.controller {
            return Err(invalid_state("delayed source-bound return lost its controller"));
        }
        let owner = (destination == Zone::Battlefield).then_some(card.owner);
        return Ok(vec![ZoneProposal::for_object(state, *object, destination, owner)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::ReanimateDeathArrivalAndAttachEquipment
        | Operation::ReturnControlledDeathWithFlyingCounter)
    {
        let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(invalid_state("death return lacks a death occurrence"));
        };
        if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(invalid_state("death equipment return changed its triggering event"));
        }
        let receipt = host.events_departure(state, subject)
            .filter(|receipt| receipt.event == event && receipt.left_battlefield_to_graveyard())
            .ok_or_else(|| invalid_state("death equipment return lost its exact arrival"))?;
        let controlled_counter = matches!(operation, Operation::ReturnControlledDeathWithFlyingCounter);
        if !receipt.effective().is_some_and(|facts| facts.has_type(CardType::Creature)
            && (!controlled_counter || (facts.controller == entry.object.controller && !facts.has_keyword(Keyword::Flying))))
            || (!controlled_counter && (receipt.before.owner != entry.object.controller || !host.events_departure_is_physical_card(receipt)))
        {
            return Err(invalid_state("death return changed its required creature or participant"));
        }
        if host.state_validate_reanimate_target(state, catalog, receipt.arrival).is_err() {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(
            state, receipt.arrival, Zone::Battlefield, Some(receipt.before.owner),
        ).map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::ReturnCounterlessDeathTapped | Operation::ReturnDeathArrivalTappedToOwner) {
        let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(invalid_state("tapped return lacks a death occurrence"));
        };
        if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility
            || entry.object.source != Some(subject)
            || !entry.trigger_occurrence.is_some_and(|trigger| trigger.cause == event)
        {
            return Err(invalid_state("counterless return changed its source or death event"));
        }
        let (arrival, owner) = if matches!(operation, Operation::ReturnCounterlessDeathTapped) {
            let receipt = host.events_departure(state, subject)
                .filter(|receipt| receipt.event == event && receipt.left_battlefield_to_graveyard())
                .ok_or_else(|| invalid_state("counterless return lost its source departure"))?;
            if !receipt.counters_before().ok_or_else(|| invalid_state("counterless return lacks counters"))?
                .values().all(|&count| count == 0)
            {
                return Ok(Vec::new());
            }
            (receipt.arrival, receipt.before.owner)
        } else {
            let Some(EventKind::ZoneChanged {
                from: Some(prior), to: Some(arrival), origin: Zone::Battlefield,
                destination: Zone::Graveyard, ..
            }) = host.events_event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("tapped return lacks its committed death move")) };
            if *prior != subject || arrival.id != subject.id
                || subject.incarnation.checked_add(1) != Some(arrival.incarnation)
            {
                return Err(invalid_state("tapped return changed its death incarnation"));
            }
            let Ok(card) = state.object(*arrival) else { return Ok(Vec::new()) };
            (*arrival, card.owner)
        };
        if host.state_validate_reanimate_target(state, catalog, arrival).is_err() {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(
            state, arrival, Zone::Battlefield, Some(owner),
        ).map_err(|error| effect_error(entry, error))?]);
    }
    if host.reanimation_is_followup_return(operation) {
        return host.reanimation_proposals(state, catalog, entry, operation);
    }
    if let Operation::ReturnContextCardLkiToOwnerHand {
        require_graveyard,
        expected_zone_change_counter,
    } = operation
    {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "return_context_card_lki_to_owner_hand requires artifact schema 6",
            ));
        }
        let Some(context_card) = context_card_lki_ref(host, state, entry) else {
            return Ok(Vec::new());
        };
        let Ok(card) = state.object(context_card) else {
            // CR 400.7: object ceased to exist or changed incarnation.
            return Ok(Vec::new());
        };
        if *require_graveyard && card.zone != Zone::Graveyard {
            return Ok(Vec::new());
        }
        if *expected_zone_change_counter && card.incarnation != context_card.incarnation {
            return Ok(Vec::new());
        }
        if card.zone == Zone::Hand {
            return Ok(Vec::new());
        }
        // CR 400.3: always return to the card's owner's hand, not controller's.
        let proposal = ZoneProposal::for_object(state, context_card, Zone::Hand, None)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    if let Operation::MoveEnchantedCreature { destination, .. } = operation {
        host.operation_validate(operation)?;
        let Some(attached_host) = host.attached_permanent_enchanted_creature_for_move(state, catalog, entry)?
            else { return Ok(Vec::new()) };
        return Ok(vec![ZoneProposal::for_object(state, attached_host, *destination, None)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::MoveEventCardToOwnerZone {
        destination,
        position,
        require_zone_change_counter,
    } = operation
    {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "move_event_card_to_owner_zone requires artifact schema 6",
            ));
        }
        match (destination, position) {
            (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => {}
            (Zone::Library, Some(pos)) => {
                pos.validate().map_err(invalid_state)?;
            }
            _ => {
                return Err(invalid_state(
                    "move_event_card_to_owner_zone requires hand/exile/graveyard without position or library with position",
                ));
            }
        }
        let blocked_event = entry.trigger_occurrence.and_then(|receipt|
            host.events_event_at(state, receipt.cause)).is_some_and(|row| matches!(row.kind,
                EventKind::Combat(np_rules_state_data::combat::CombatEvent::BlockingPairs { .. })
                | EventKind::AttackerBecameBlocked { .. }));
        let opponent_discard = matches!(entry.trigger_context, np_rules_state_data::events::occurrences::TriggerContext::Discard { event }
            if matches!(host.events_event_at(state, event).map(|row| &row.kind),
                Some(EventKind::EffectDiscarded { .. })));
        if opponent_discard && ((*destination, *position, *require_zone_change_counter) != (Zone::Hand, None, true)
            || !resolution_ability(host, catalog, entry)?.is_some_and(|ability| matches!(ability.kind,
                AbilityKind::Triggered { event: np_card_program::artifacts::TriggerEvent::SelfDiscardedByOpponentEffect })))
        {
            return Err(invalid_state("public opponent discard movement requires its exact owner-hand result"));
        }
        let arrival = if blocked_event {
            if (*destination, *position, *require_zone_change_counter) != (Zone::Hand, None, true) {
                return Err(invalid_state("blocked-attacker zone result requires return to its owner's hand"));
            }
            let authorized = resolution_ability(host, catalog, entry)?.is_some_and(|ability| {
                matches!(&ability.kind, AbilityKind::Triggered { event } if
                    matches!(event.subscriptions(), [sub] if matches!(sub.timing,
                        np_card_program::event_spec::subscriptions::Timing::BecomesBlocked { subject: np_card_program::event_spec::subscriptions::BecomesBlockedSubject::Controlled })))
                    && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller && optional.body.as_slice() == std::slice::from_ref(operation))
            });
            if !authorized {
                return Err(invalid_state("blocked attacker return requires the authored optional result"));
            }
            Some((host.bindings_blocked_attacker(state, entry)?, Zone::Battlefield))
        } else if matches!(entry.trigger_context, np_rules_state_data::events::occurrences::TriggerContext::Damage { .. }) {
            use np_card_program::artifacts::{DamageDealtFilter,TriggerEvent};
            let authorized=resolution_ability(host, catalog,entry)?.is_some_and(|ability|
                matches!(&ability.kind, AbilityKind::Triggered {event:TriggerEvent::DamageDealtFiltered {
                    filter,batch:false,limit:None,intervening:None,
                }} if *filter==DamageDealtFilter::permanent_damage_to_controller())
                && ability.instructions.as_slice()==[Operation::MoveEventCardToOwnerZone {
                    destination:Zone::Hand,position:None,require_zone_change_counter:true,
                }]
            );
            if !authorized || (*destination,*position,*require_zone_change_counter)!=(Zone::Hand,None,true) {
                return Err(invalid_state("damage dealer return lacks the exact owner-hand instruction"));
            }
            let (dealer,_)=host.player_hit_player_hit(state,entry,false)?;
            Some((dealer,Zone::Battlefield))
        } else {
            resolve_event_card_arrival(host, state, entry)?
        };
        let Some((arrival, expected_origin)) = arrival else {
            return Ok(Vec::new());
        };
        let Ok(card) = state.object(arrival) else {
            // CR 400.7: object ceased to exist or changed incarnation.
            return Ok(Vec::new());
        };
        if card.zone != expected_origin || ((blocked_event
            || matches!(entry.trigger_context,np_rules_state_data::events::occurrences::TriggerContext::Damage { .. })) && card.phased_out)
        {
            return Ok(Vec::new());
        }
        if *require_zone_change_counter && card.incarnation != arrival.incarnation {
            return Ok(Vec::new());
        }
        if card.zone == *destination {
            return Ok(Vec::new());
        }
        // CR 400.3: always move to the card's owner's destination zone.
        let proposal = ZoneProposal::for_object(state, arrival, *destination, None)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    if matches!(
        operation,
        Operation::GrantCastPermission {
            grant: np_card_program::artifacts::instruction::CastPermissionGrant::LinkedSubtypeDeathCast {
                phase: np_card_program::artifacts::instruction::LinkedDeathCastPhase::Exile,
                ..
            },
        }
    ) {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "linked subtype death exile requires artifact schema 6",
            ));
        }
        let Some((arrival, expected_origin)) = resolve_event_card_arrival(host, state, entry)? else {
            return Ok(Vec::new());
        };
        let Ok(card) = state.object(arrival) else {
            // CR 400.7: object ceased to exist or changed incarnation.
            return Ok(Vec::new());
        };
        if card.zone != expected_origin
            || card.zone != Zone::Graveyard
            || card.incarnation != arrival.incarnation
        {
            return Ok(Vec::new());
        }
        let proposal = ZoneProposal::for_object(state, arrival, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    if let Operation::Haunt { target } = operation
        && host.bindings_legal_target_object(state, catalog, entry, usize::from(*target))?.is_none()
    {
        return Ok(Vec::new());
    }
    if matches!(operation, Operation::ExileDeathForReflexive { .. } | Operation::Haunt { .. }) {
        let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context
            else { return Err(invalid_state("self-death exile requires one subscribed event")); };
        if entry.object.source != Some(subject)
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(invalid_state("self-death exile requires its exact source receipt"));
        }
        let Some(EventKind::ZoneChanged {
            from: Some(prior), origin: Zone::Battlefield, to: Some(arrival),
            destination: Zone::Graveyard, ..
        }) = host.events_event_at(state, event).map(|event| &event.kind) else {
            return Err(invalid_state("self-death exile lost its graveyard arrival"));
        };
        if *prior != subject {
            return Err(invalid_state("self-death exile names another source"));
        }
        if !state.object(*arrival).is_ok_and(|card| card.zone == Zone::Graveyard) {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(state, *arrival, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::ExileDistinctControllerTargets) {
        let expected = np_card_program::artifacts::instruction::DeathExileResult::ExileCreaturePerOpponent.trigger();
        if entry.reflexive_body.as_slice() != std::slice::from_ref(&expected) {
            return Err(invalid_state("per-opponent exile lost its reflexive program"));
        }
        let (_, _, groups) = reflexive_trigger_parts(&entry.reflexive_body);
        let [group] = groups else { return Err(invalid_state("expected one opponent group")); };
        return host.zone_results_retained_player_moves(state, catalog, entry, group, Zone::Exile);
    }
    if matches!(operation, Operation::ReturnDistinctOpponentPermanentsToHand) {
        let Some(ability) = resolution_ability(host, catalog, entry)? else {
            return Err(invalid_state("per-opponent return lost its activation"));
        };
        let [group] = ability.target_groups.as_slice() else {
            return Err(invalid_state("per-opponent return lost its group"));
        };
        return host.zone_results_retained_player_moves(state, catalog, entry, group, Zone::Hand);
    }
    if matches!(operation, Operation::ExileDeathArrivals) {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "exile_death_arrivals requires artifact schema 6",
            ));
        }
        let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context
        else {
            return Err(invalid_state(
                "exile_death_arrivals requires a subscribed-zone trigger context",
            ));
        };
        let mut death_arrivals = Vec::new();
        match host.events_event_at(state, event).map(|row| &row.kind) {
            Some(EventKind::ZoneChanged {
                from,
                origin: Zone::Battlefield,
                to,
                destination: Zone::Graveyard,
                ..
            }) => {
                if *from != Some(subject) && *to != Some(subject) {
                    return Err(invalid_state(
                        "exile_death_arrivals event does not match its bound subject",
                    ));
                }
                if let Some(arrival) = *to {
                    death_arrivals.push(arrival);
                }
            }
            Some(EventKind::ZoneCohort { members }) => {
                if !members.iter().any(|member| member.subject == subject) {
                    return Err(invalid_state(
                        "exile_death_arrivals cohort does not contain its bound subject",
                    ));
                }
                for member in members {
                    if let Some(EventKind::ZoneChanged {
                        origin: Zone::Battlefield,
                        destination: Zone::Graveyard,
                        to: Some(arrival),
                        ..
                    }) = host.events_event_at(state, member.event).map(|row| &row.kind)
                    {
                        death_arrivals.push(*arrival);
                    }
                }
            }
            Some(EventKind::ZoneChanged { .. }) => {
                return Err(invalid_state(
                    "exile_death_arrivals requires a battlefield-to-graveyard event",
                ));
            }
            _ => {
                return Err(invalid_state(
                    "exile_death_arrivals requires a committed zone-change or cohort event",
                ));
            }
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::new();
        for arrival in death_arrivals {
            if !seen.insert(arrival) {
                continue;
            }
            let Ok(card) = state.object(arrival) else {
                // CR 400.7: object ceased to exist or changed incarnation.
                continue;
            };
            if card.zone != Zone::Graveyard {
                continue;
            }
            let proposal = ZoneProposal::for_object(state, arrival, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::PutExiledCardInOwnerGraveyard { target } = operation {
        let Some(card) = host.bindings_legal_target_object(state, catalog, entry, usize::from(*target))? else {
            return Ok(Vec::new());
        };
        return Ok(vec![ZoneProposal::for_object(state, card, Zone::Graveyard, None)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::PutGraveyardTargetsInLibrary {
        scope: np_card_program::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer, ..
    }) {
        return host.put_graveyard_targets_in_library_announced_player_proposals(state, catalog, entry);
    }
    if let Operation::MovePublicZoneSet { selection } = operation {
        return host.zone_results_public_moves(state, catalog, entry, selection);
    }
    if let Operation::MovePublicZoneSetWithFollowup {
        selection,
        followup,
    } = operation
    {
        ensure_supported_public_zone_followup(catalog, followup)?;
        return host.zone_results_public_moves(state, catalog, entry, selection);
    }
    if let Operation::LinkedExileSetup { lifetime, subject } = operation {
        return host.linked_exile_linked_exile_setup_proposals(
            state, catalog, entry, *lifetime, subject,
        );
    }
    if let Operation::AirbendTargets { subjects } = operation {
        return host.airbend_proposals(state, catalog, entry, *subjects);
    }
    if matches!(operation, Operation::ExileBelowRevealedManaValue | Operation::ExileTargetUpToRevealedPower) {
        return host.revealed_exile_proposals(state, catalog, entry,
            matches!(operation, Operation::ExileTargetUpToRevealedPower));
    }
    if matches!(operation, Operation::ExileSourceWithAttacker) {
        let Some(attacker) = host.bindings_legal_target_object(state, catalog, entry, 0)? else {
            return Ok(Vec::new());
        };
        let source = host.bindings_live_battlefield_source(state, entry);
        return [source.filter(|&object| object != attacker), Some(attacker)]
            .into_iter()
            .flatten()
            .map(|object| ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error)))
            .collect();
    }
    if let Operation::ExileGraveyardGroupWithLife { outcome } = operation {
        if *outcome == np_card_program::artifacts::instruction::GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource {
            let Some(object) = host.bindings_legal_target_object(state, catalog, entry, 0)? else {
                return Ok(Vec::new());
            };
            let proposal = ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != Zone::Graveyard {
                return Err(invalid_state("optional exile lost its public graveyard target"));
            }
            return Ok(vec![proposal]);
        }
        return host.zone_results_selected_graveyard_exiles(state, catalog, entry, outcome.maximum());
    }
    if let Operation::ExileGraveyardGroupForCopies { copies } = operation {
        use np_card_program::artifacts::instruction::GraveyardExileCopies;
        let maximum = match copies {
            GraveyardExileCopies::OneZombie | GraveyardExileCopies::OptionalDemon => 1,
            GraveyardExileCopies::AnnouncedZombies =>
                u16::try_from(host.bindings_paid_announced_x(state, catalog, entry)?)
                    .map_err(|_| invalid_state("exile copy declaration exceeds its bound"))?,
        };
        return host.zone_results_selected_graveyard_exiles(state, catalog, entry, maximum);
    }
    if matches!(operation, Operation::ExileGraveyardGroupForClue { .. }) {
        return host.zone_results_selected_graveyard_exiles(state, catalog, entry, 1);
    }
    let exile_slots: Option<&[u8]> = match operation {
        Operation::ExileTargets { targets } => Some(targets),
        Operation::ExileSameGraveyardThenDrain => Some(&[0, 1]),
        _ => None,
    };
    if let Some(targets) = exile_slots {
        let declared = single_declared_target_group_len(host, entry)?;
        if matches!(operation, Operation::ExileSameGraveyardThenDrain)
            && declared != Some(entry.object.targets.len())
        {
            return Err(invalid_state("exile drain lost its announced same-graveyard group"));
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            // A ranged group only binds its declared prefix. Keep flat slot checks strict.
            if declared.is_some_and(|count| usize::from(slot) >= count) {
                continue;
            }
            let slot = usize::from(slot);
            let subject = if declared.is_some() {
                let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, slot)? else {
                    continue;
                };
                subject
            } else {
                let Some(bound) = host.bindings_current_bound_target(state, entry, slot)? else {
                    continue;
                };
                object_operand(Some(bound))?
            };
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target exile repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(state, subject, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::MoveAnnouncedTargets { movement } = operation {
        use np_card_program::artifacts::instruction::AnnouncedTargetMove;
        let (origin, destination, controller) = match movement {
            AnnouncedTargetMove::BattlefieldToOwnerHand => (Zone::Battlefield, Zone::Hand, None),
            AnnouncedTargetMove::BattlefieldToExile => (Zone::Battlefield, Zone::Exile, None),
            AnnouncedTargetMove::GraveyardToExile => (Zone::Graveyard, Zone::Exile, None),
            AnnouncedTargetMove::OwnGraveyardToBattlefield =>
                (Zone::Graveyard, Zone::Battlefield, Some(entry.object.controller)),
        };
        let count = single_declared_target_group_len(host, entry)?
            .filter(|&count| count == entry.object.targets.len())
            .ok_or_else(|| invalid_state("Announced move lost its exact target group"))?;
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(count);
        for slot in 0..count {
            let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, slot)? else {
                continue;
            };
            let proposal = ZoneProposal::for_object(state, subject, destination, controller)
                .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != origin || !seen.insert(subject) {
                return Err(invalid_state("Announced move lost a distinct target or its origin"));
            }
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if matches!(operation, Operation::ReturnAnnouncedGraveyardTargetsToHand) {
        let count = if resolution_ability(host, catalog, entry)?.is_some_and(|ability|
            np_card_program::artifacts::TargetGroup::own_graveyard_per_color(&ability.target_groups))
        {
            let groups = host.bindings_declared_target_groups(entry)?;
            if groups.len() != 5 {
                return Err(invalid_state("per-color return lost its five announced groups"));
            }
            let mut len = 0;
            for (index, group) in groups.iter().enumerate() {
                let slots = host.actions_bound_group(groups, &entry.object.targets, group.group)?;
                if usize::from(group.group.0) != index || slots.len() > 1 {
                    return Err(invalid_state("per-color return changed a declared color role"));
                }
                len += slots.len();
            }
            len
        } else {
            single_declared_target_group_len(host, entry)?
                .ok_or_else(|| invalid_state("graveyard return lost its declared target set"))?
        };
        if count != entry.object.targets.len() {
            return Err(invalid_state("graveyard return target count differs from its declaration"));
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut moves = Vec::new();
        for slot in 0..count {
            let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, slot)? else {
                continue;
            };
            let card = state.object(subject).map_err(invalid_state)?;
            if card.zone != Zone::Graveyard || card.owner != entry.object.controller || !seen.insert(subject) {
                return Err(invalid_state("graveyard return has invalid object or owner"));
            }
            moves.push(ZoneProposal::for_object(state, subject, Zone::Hand, None)
                .map_err(|error| effect_error(entry, error))?);
        }
        return Ok(moves);
    }
    if let Operation::ReturnToHandTargets { targets } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "multi-target return to hand requires artifact schema 6",
            ));
        }
        let single_group_len = single_declared_target_group_len(host, entry)?;
        // This pair has an obligatory first player and a separate optional object.
        // An absent second group is a legal empty result, never a missing flat slot.
        if targets.as_slice()==[1]
            && let Some(ability)=resolution_ability(host, catalog,entry)?
            && np_card_program::artifacts::target_plan::ordered_extra_turn_and_return_body(
                &ability.target_groups,
                &ability.instructions,
            )
            && host.bindings_bound_target_group(entry,1)?.is_empty()
        {
            return Ok(Vec::new());
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            let slot_index = usize::from(slot);
            if single_group_len.is_some_and(|len| slot_index >= len) {
                continue;
            }
            let Some(subject) = host.bindings_legal_target_object(state, catalog, entry, slot_index)?
            else {
                continue;
            };
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target return to hand repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(state, subject, Zone::Hand, None)
                .map_err(|error| effect_error(entry, error))?;
            let suspended = if proposal.origin == Zone::Exile && targets == &[0] {
                let ability = resolution_ability(host, catalog, entry)?;
                matches!(instruction_target_bindings(host, catalog, ability, entry)?.as_slice(),
                    [np_card_program::artifacts::TargetRequirement::PermanentOrSuspended {
                        battlefield: np_card_program::artifacts::action_targets::SuspendedBattlefieldBranch::NonlandPermanent,
                    }])
            } else {
                false
            };
            if !matches!(proposal.origin, Zone::Battlefield | Zone::Graveyard) && !suspended {
                return Err(invalid_state("return to hand lost its declared source zone"));
            }
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::ReanimateTargets { targets, .. } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "multi-target reanimation requires artifact schema 6",
            ));
        }
        let declared = single_declared_target_group_len(host, entry)?;
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            let index = usize::from(slot);
            if declared.is_some_and(|count| index >= count) {
                continue;
            }
            let Some(bound) = host.bindings_current_bound_target(state, entry, index)? else {
                continue;
            };
            if declared.is_some() && !host.actions_target_is_legal(
                state, catalog, host.bindings_target_context(entry),
                &np_card_program::artifacts::action_targets::TargetGroup::own_recent_graveyard_creatures().requirement,
                &bound,
            )? {
                continue;
            }
            let subject = object_operand(Some(bound))?;
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target reanimation repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(
                state,
                subject,
                Zone::Battlefield,
                Some(entry.object.controller),
            )
            .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != Zone::Graveyard {
                return Err(invalid_state(
                    "multi-target reanimation lost its graveyard binding",
                ));
            }
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if matches!(operation, Operation::SacrificeAllBattlefieldCreatures) {
        return host.linked_exile_cohorts_battlefield_creature_sacrifice_proposals(state, catalog, entry);
    }
    if matches!(operation, Operation::SacrificeOtherBattlefieldCreatures
        | Operation::ReturnGraveyardCreaturesExceptSacrificed)
    {
        return host.linked_exile_cohorts_cast_entry_exchange_proposals(state, catalog, entry, operation);
    }
    if matches!(operation, Operation::ReturnDelayedLinkedCohort { .. })
        && !matches!(entry.trigger_context, np_rules_state_data::events::occurrences::TriggerContext::Delayed { .. })
    {
        return Err(invalid_state("linked cohort return requires its scheduled occurrence"));
    }
    if matches!(operation, Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
        | Operation::ReturnDelayedLinkedCohort { .. } | Operation::ReturnLinkedWithFirstStrike
        | Operation::ReturnLinkedWithSubtypeDraw { .. })
    {
        return host.linked_exile_owner_return_proposals(state, entry);
    }
    if let Operation::ReturnLinkedExiled {
        lifetime,
        destination,
        tapped,
        ..
    } = operation
    {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "linked exile return requires artifact schema 6",
            ));
        }
        if *tapped && *destination == LinkedReturnDestination::Hand {
            return Err(invalid_artifact(
                "linked exile returned to hand cannot enter tapped",
            ));
        }
        let source = if matches!(lifetime, np_rules_state_data::state::ExileLinkLifetime::Champion { .. }) {
            host.champion_source(state, entry, false)?
        } else {
            entry.object.source.ok_or_else(|| invalid_state("linked exile return lost its source incarnation"))?
        };
        let targets = host.state_linked_exile_return_targets_checked(state, source, *lifetime)
            .map_err(|error| effect_error(entry, error))?;
        return match destination {
            LinkedReturnDestination::BattlefieldOwner => targets
                .into_iter()
                .map(|(subject, owner)| {
                    ZoneProposal::for_object(state, subject, Zone::Battlefield, Some(owner))
                        .map_err(|error| effect_error(entry, error))
                })
                .collect(),
            LinkedReturnDestination::BattlefieldController => {
                if !state
                    .player(entry.object.controller)
                    .map_err(|error| effect_error(entry, error))?
                    .in_game
                {
                    return Ok(Vec::new());
                }
                targets
                    .into_iter()
                    .map(|(subject, _owner)| {
                        ZoneProposal::for_object(
                            state,
                            subject,
                            Zone::Battlefield,
                            Some(entry.object.controller),
                        )
                        .map_err(|error| effect_error(entry, error))
                    })
                    .collect()
            }
            LinkedReturnDestination::Hand => targets
                .into_iter()
                .map(|(subject, _owner)| {
                    ZoneProposal::for_object(state, subject, Zone::Hand, None)
                        .map_err(|error| effect_error(entry, error))
                })
                .collect(),
        };
    }
    if matches!(operation, Operation::ReanimateDepartedPermanent) {
        let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(invalid_state("linked return requires a single committed departure"));
        };
        if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility
            || !entry.trigger_occurrence.is_some_and(|trigger| trigger.cause == event)
        {
            return Err(invalid_state("linked return lost its triggering event"));
        }
        let Some(EventKind::ZoneChanged {
            from: Some(prior), origin: Zone::Battlefield, to, destination, ..
        }) = host.events_event_at(state, event).map(|row| &row.kind) else {
            return Err(invalid_state("linked return did not observe a battlefield departure"));
        };
        if *prior != subject {
            return Err(invalid_state("linked return refers to the wrong departure"));
        }
        if !matches!(destination, Zone::Graveyard | Zone::Exile | Zone::Command) {
            return Ok(Vec::new());
        }
        let Some(arrival) = *to else { return Ok(Vec::new()) };
        if prior.id != arrival.id || prior.incarnation.checked_add(1) != Some(arrival.incarnation) {
            return Err(invalid_state("linked return changed the arrival incarnation"));
        }
        if !host.state_can_return_departed_permanent(state, catalog, arrival, *destination)
            || !state.player(entry.object.controller).is_ok_and(|player| player.in_game)
        {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(
            state, arrival, Zone::Battlefield, Some(entry.object.controller),
        ).map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::DeathReturnWithCounter { entry_counter } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "death_return_with_counter requires artifact schema 6",
            ));
        }
        let Some(source) = entry.object.source else {
            return Ok(Vec::new());
        };
        let Some(receipt) = host.events_departure(state, source) else {
            return Ok(Vec::new());
        };
        if !receipt.left_battlefield_to_graveyard() {
            return Ok(Vec::new());
        }
        let Some(counters_before) = receipt.counters_before() else {
            return Err(invalid_state(
                "death_return_with_counter missing departure counter snapshot",
            ));
        };
        if counters_before
            .get(entry_counter.name())
            .copied()
            .unwrap_or(0)
            > 0
        {
            return Ok(Vec::new());
        }
        let Ok(card) = state.object(receipt.arrival) else {
            // Card moved, was exiled, or ceased to exist since dying (CR 400.7).
            return Ok(Vec::new());
        };
        if card.zone != Zone::Graveyard
            || card.kind.is_token()
            || !state
                .player(card.owner)
                .is_ok_and(|seat| seat.in_game)
        {
            return Ok(Vec::new());
        }
        let proposal = ZoneProposal::for_object(
            state,
            receipt.arrival,
            Zone::Battlefield,
            Some(card.owner),
        )
        .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    let destination = match operation {
        Operation::MoveSpellOrPermanent { destination } => destination.zone_and_position().0,
        Operation::ReturnSpellToHand { or_creature: true }
        | Operation::ReturnOpponentSpellOrNonlandToHand
        | Operation::ReturnToHand { .. } | Operation::ReturnSourceToHand
        | Operation::ReturnElfCardAndGainPowerLife { .. } => Zone::Hand,
        Operation::SacrificeSourceUnlessEscaped => {
            let occurrence = entry.trigger_occurrence
                .ok_or_else(|| invalid_state("escape exception lacks its actual entry"))?;
            let source = entry.object.source
                .ok_or_else(|| invalid_state("escape exception lacks its original source"))?;
            if !matches!(host.events_event_at(state, occurrence.cause).map(|row| &row.kind),
                Some(EventKind::ZoneChanged { to: Some(arrived), origin,
                    destination: Zone::Battlefield, .. }) if *arrived == source && *origin != Zone::Battlefield)
            {
                return Err(invalid_state("escape exception changed its original arrival"));
            }
            if host.events_occurrences_entered_using_escape(state, source, occurrence.cause) {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::SacrificeSourceUnlessCastWith { color } => {
            let occurrence = entry.trigger_occurrence.ok_or_else(||
                invalid_state("entry sacrifice lost its trigger occurrence"))?;
            let source = match entry.trigger_context {
                np_rules_state_data::events::occurrences::TriggerContext::Entry { permanent } => permanent,
                np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event }
                    if event == occurrence.cause => subject,
                _ => return Err(invalid_state("entry sacrifice lost its source entry")),
            };
            if Some(source) != entry.object.source {
                return Err(invalid_state("entry sacrifice changed its original source"));
            }
            if host.events_occurrences_entry_spent_color(state, source, occurrence.cause, *color)
                .map_err(|error| effect_error(entry, error))?
            {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::CumulativeUpkeepLife { .. } | Operation::CumulativeUpkeepObjects { .. } | Operation::CumulativeUpkeepAddMana { .. } | Operation::CumulativeUpkeepUnits { .. } => {
            if !host.cumulative_upkeep_can_sacrifice(state, entry)? {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::SacrificeSourceAtAttackerCounterThreshold { minimum } => {
            let Some(attacker) = host.bindings_event_counter_object(state, entry, np_card_program::artifacts::instruction::EventCounterBinding::CounterObject)
                else { return Ok(Vec::new()) };
            let Some(source) = host.bindings_live_battlefield_source(state, entry)
                else { return Ok(Vec::new()) };
            if state.object(source)?.controller != entry.object.controller
                || state.counter_count(attacker, CounterKind::PlusOnePlusOne.name())? < *minimum
            {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::SacrificeSource | Operation::SacrificeSourceByCurrentController
        | Operation::SacrificeSourceForLandSearch { .. }
                    | Operation::SacrificeSourceForTokens { .. } => Zone::Graveyard,
        Operation::Exile { .. } | Operation::ExileOwnGraveyardPermanentForPlay
        | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. } => Zone::Exile,
        Operation::ReanimateAttacking | Operation::Reanimate { .. }
        | Operation::ReanimateWithSubtypeEntryCounter { .. }
        | Operation::ReanimateThenGainToughness
        | Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::ReanimateSourceWithCounter { .. }
        | Operation::UnearthSource => Zone::Battlefield,
        Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::MoveToOwnerLibrary { .. } => Zone::Library,
        Operation::MoveSourceToOwnerZone { destination, .. } => *destination,
        _ => {
            return Err(invalid_state(
                "zone continuation does not match the active operation",
            ));
        }
    };
    let controller = (destination == Zone::Battlefield).then_some(entry.object.controller);
    let subject = if matches!(
        operation,
        Operation::ReanimateSourceTapped
            | Operation::ReanimateSourceUntapped
            | Operation::ReanimateSourceWithCounter { .. }
            | Operation::UnearthSource
            | Operation::CumulativeUpkeepLife { .. }
            | Operation::CumulativeUpkeepAddMana { .. }
            | Operation::CumulativeUpkeepUnits { .. }
            | Operation::CumulativeUpkeepObjects { .. }
            | Operation::SacrificeSource
            | Operation::SacrificeSourceByCurrentController
            | Operation::SacrificeSourceUnlessCastWith { .. }
            | Operation::SacrificeSourceUnlessEscaped
            | Operation::SacrificeSourceAtAttackerCounterThreshold { .. }
            | Operation::SacrificeSourceForLandSearch { .. }
            | Operation::SacrificeSourceForTokens { .. }
            | Operation::ReturnSourceToHand
            | Operation::MoveSourceToOwnerZone { .. }
    ) {
        entry
            .object
            .source
            .ok_or_else(|| invalid_state("self zone move lost its announced source"))?
    } else {
        object_operand(target)?
    };
    let proposal = ZoneProposal::for_object(state, subject, destination, controller)
        .map_err(|error| effect_error(entry, error))?;
    if matches!(
        operation,
        Operation::ReanimateAttacking | Operation::Reanimate { .. }
        | Operation::ReanimateWithSubtypeEntryCounter { .. }
        | Operation::ReanimateThenGainToughness
        | Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::ReanimateSourceWithCounter { .. }
        | Operation::UnearthSource
    ) && (proposal.origin != Zone::Graveyard || proposal.owner != entry.object.controller)
    {
        return Err(invalid_state(
            "reanimation lost its original own graveyard binding",
        ));
    }
    Ok(vec![proposal])
}

pub fn ordinary_zone_options(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    proposals: &[ZoneProposal],
) -> Result<np_rules_state_data::events::ZoneOptions, Error> {
    let entry_counters = match operation {
        Operation::ReturnDelayedLinkedCohort { arrival } => {
            use np_card_program::artifacts::instruction::LinkedBlinkArrival;
            let settings: &[(Option<CardType>, CounterKind)] = match arrival {
                LinkedBlinkArrival::None | LinkedBlinkArrival::Haste => &[],
                LinkedBlinkArrival::PlusOneCounter => &[(None, CounterKind::PlusOnePlusOne)],
                LinkedBlinkArrival::CreatureCounter => &[(Some(CardType::Creature), CounterKind::PlusOnePlusOne)],
                LinkedBlinkArrival::CreatureAndPlaneswalkerCounters => &[
                    (Some(CardType::Creature), CounterKind::PlusOnePlusOne),
                    (Some(CardType::Planeswalker), CounterKind::Loyalty),
                ],
            };
            proposals.iter().flat_map(|proposal| settings.iter().map(|&(ty, kind)|
                np_rules_state_data::events::zone::ConditionalEntryCounter {
                    object: proposal.object, kind, count:1, required_type:ty, required_subtype:None,
                }
            )).collect()
        }
        Operation::ReanimateWithSubtypeEntryCounter { subtype, count } => proposals.iter().map(|proposal|
            np_rules_state_data::events::zone::ConditionalEntryCounter {
                object: proposal.object, kind: CounterKind::PlusOnePlusOne,
                count: *count, required_type: Some(CardType::Creature), required_subtype: Some(subtype.clone()),
            }).collect(),
        Operation::ReturnControlledDeathWithFlyingCounter => proposals.iter().map(|proposal|
            np_rules_state_data::events::zone::ConditionalEntryCounter {
                object: proposal.object,
                kind: CounterKind::Keyword(np_card_program::artifacts::instruction::CounterKeyword::Flying),
                count: 1,
                required_type: None, required_subtype: None,
            }).collect(),
        Operation::Reanimate {
            target,
            entry_counter: Some(counter),
        } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target))
            else {
                return Err(invalid_state(
                    "conditional entry counter lacks its authorized permanent",
                ));
            };
            vec![np_rules_state_data::events::zone::ConditionalEntryCounter {
                object: *object,
                kind: counter.kind,
                count: counter.count,
                required_type: Some(counter.required_type), required_subtype: None,
            }]
        }
        Operation::ReanimateWithFollowup { .. }
        | Operation::ReanimateControllerGraveyardTop { .. } => {
            host.reanimation_entry_counters(operation, proposals)
        }
        Operation::ReanimateTargets {
            entry_counter: Some(counter),
            ..
        } => proposals
            .iter()
            .map(|proposal| np_rules_state_data::events::zone::ConditionalEntryCounter {
                object: proposal.object,
                kind: counter.kind,
                count: counter.count,
                required_type: Some(counter.required_type), required_subtype: None,
            })
            .collect(),
        Operation::DeathReturnWithCounter { entry_counter } => {
            let required_type = entry
                .object
                .source
                .and_then(|source| host.events_departure(state, source))
                .and_then(|receipt| catalog.card(&receipt.before.definition))
                .and_then(|def| def.card_types.first().copied())
                .unwrap_or(CardType::Creature);
            proposals
                .iter()
                .map(|proposal| np_rules_state_data::events::zone::ConditionalEntryCounter {
                    object: proposal.object,
                    kind: *entry_counter,
                    count: 1,
                    required_type: Some(required_type), required_subtype: None,
                })
                .collect()
        }
        _ => Vec::new(),
    };
    let enters_tapped = match operation {
        Operation::ReturnCounterlessDeathTapped | Operation::ReturnDeathArrivalTappedToOwner =>
            proposals.iter().map(|proposal| proposal.object).collect(),
        Operation::ReanimateAttacking => {
            let [proposal] = proposals else { return Err(invalid_state("Missing reanimation proposal")); };
            host.choose_option_chosen_attack(state, catalog, entry, proposal.object)?;
            vec![proposal.object]
        }
        Operation::ReanimateSourceTapped | Operation::ReanimateSourceWithCounter { tapped: true, .. } =>
            entry.object.source.into_iter().collect(),
        Operation::ReanimateContextCardLki { tapped: true, .. }
        | Operation::ReanimateTargets { tapped: true, .. }
        | Operation::ReanimateWithFollowup { tapped: true, .. }
        | Operation::ReanimateControllerGraveyardTop { tapped: true, .. }
        | Operation::ReturnLinkedExiled { tapped: true, .. } => {
            proposals.iter().map(|proposal| proposal.object).collect()
        }
        Operation::MovePublicZoneSet { selection }
        | Operation::MovePublicZoneSetWithFollowup { selection, .. } => {
            host.zone_results_public_moves_enters_tapped(selection, proposals)
        }
        _ => Vec::new(),
    };
    let enters_transformed = match operation {
        Operation::ReanimateContextCardLki { transformed_entry: true, .. } => proposals.iter().map(|proposal| proposal.object).collect(),
        Operation::ReturnLinkedExiled { transformed: true, .. }
        | Operation::ReanimateAttachmentDeparture { transformed: true, .. } => proposals
            .iter()
            .filter(|proposal| proposal.destination == Zone::Battlefield)
            .map(|proposal| proposal.object)
            .collect(),
        _ => Vec::new(),
    };
    let library_positions = match operation {
        Operation::MoveSpellOrPermanent { destination } => proposals.iter().filter_map(|proposal| {
            destination.zone_and_position().1.map(|position| np_rules_state_data::events::zone::LibraryPlacement {
                object: proposal.object, position,
            })
        }).collect(),
        Operation::MoveToOwnerLibrary { position, .. }
        | Operation::PutGraveyardTargetsInLibrary {
            position,
            scope: np_card_program::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer,
        } => proposals
            .iter()
            .map(|proposal| np_rules_state_data::events::zone::LibraryPlacement {
                object: proposal.object,
                position: *position,
            })
            .collect(),
        Operation::MoveSourceToOwnerZone {
            destination: Zone::Library,
            position: Some(position),
        }
        | Operation::MoveEnchantedCreature {
            destination: Zone::Library,
            position: Some(position),
        }
        | Operation::MoveEventCardToOwnerZone {
            destination: Zone::Library,
            position: Some(position),
            ..
        } => proposals
            .iter()
            .map(|proposal| np_rules_state_data::events::zone::LibraryPlacement {
                object: proposal.object,
                position: *position,
            })
            .collect(),
        _ => Vec::new(),
    };
    Ok(np_rules_state_data::events::ZoneOptions {
        attacking_hand_entry: None,
        enchantment_return: if matches!(operation, Operation::ReanimateContextCardLki { return_as_enchantment: true, .. }) && !proposals.is_empty() {
            Some(entry.trigger_occurrence.ok_or_else(|| invalid_state("enchantment return lost its death"))?.cause)
        } else {
            None
        },
        counterless_stun_return: if matches!(operation, Operation::ReturnCounterlessDeathTapped) {
            Some(entry.trigger_occurrence.ok_or_else(|| invalid_state("stun return lost its event"))?.cause)
        } else {
            None
        },
        distinct_land_entry: None,
        throne_entry: None,
        declared_back_land: None,
        reanimated_form: match (operation, proposals) {
            (Operation::ReanimateWithForm { form, .. }
                | Operation::ReanimateObservedDeathWithForm { form }, [proposal]) => Some((proposal.object, *form)),
            _ => None,
        },
        fixed_entry_counter: match operation {
            Operation::ReanimateContextCardLki { entry_counter: Some(counter), .. } => {
                let [proposal] = proposals else {
                    return Err(invalid_state("death return entry counter needs its exact graveyard proposal"));
                };
                Some((proposal.object, np_card_program::artifacts::instruction::LinkedEntryCounter {
                    kind: counter.kind,
                    count: counter.count,
                }))
            }
            Operation::ReanimateOwnCreatureWithRider {
                rider: np_card_program::artifacts::instruction::ReanimateCreatureRider::ChosenCreatureTypeFinality,
            } => {
                let [proposal] = proposals else {
                    return Err(invalid_state("chosen-type finality requires its exact graveyard proposal"));
                };
                Some((proposal.object, np_card_program::artifacts::instruction::LinkedEntryCounter {
                    kind: CounterKind::Finality, count: 1,
                }))
            }
            Operation::ReanimateSourceWithCounter { counter, .. } => {
                let [proposal] = proposals else { return Err(invalid_state(
                    "fixed self-return counter requires its exact graveyard proposal"
                )); };
                Some((proposal.object, *counter))
            }
            _ => None,
        },
        entry_counters,
        library_positions,
        cause: if matches!(operation, Operation::SacrificeOtherBattlefieldCreatures
            | Operation::ReturnGraveyardCreaturesExceptSacrificed)
        {
            Some(host.linked_exile_cohorts_cast_entry_exchange_cause(entry)?)
        } else if matches!(operation, Operation::ExileOwnGraveyardPermanentForPlay) {
            Some(host.events_own_graveyard_play_declaration(state, entry)?)
        } else if matches!(operation, Operation::ReturnLinkedWithSubtypeDraw { .. }) && entry.is_copy {
            entry.public_announcement
        } else if catalog.schema_version() >= 5 {
            cause(entry)
        } else {
            None
        },
        enters_tapped,
        enters_transformed,
        milled: false,
    })
}

pub fn start_zone_change(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let proposals = movement_proposals(host, state, catalog, entry, operation, target)?;
    if proposals.is_empty() {
        if matches!(operation, Operation::PutGraveyardTargetsInLibrary {
            scope: np_card_program::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer, ..
        }) && let Some(player) = host.put_graveyard_targets_in_library_valid_announced_player(state, catalog, entry)?
        {
            host.events_shuffle_library_for_effect(state, player, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        if let Some(source) = entry.object.source {
            let lifetime = match operation {
                Operation::ReturnLinkedExiled { lifetime, .. } => Some(*lifetime),
                Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
                | Operation::ReturnDelayedLinkedCohort { .. }
                | Operation::ReturnLinkedWithFirstStrike
                | Operation::ReturnLinkedWithSubtypeDraw { .. } => {
                    Some(np_rules_state_data::state::ExileLinkLifetime::LinkedSourceEffect)
                }
                _ => None,
            };
            if let Some(lifetime) = lifetime {
                state.drain_exile_links_for_source(source, lifetime);
            }
        }
        return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
    }
    let options = ordinary_zone_options(host, state, catalog, entry, operation, &proposals)?;
    if host.death_returns_needs_aura_entry(state, catalog, operation, &proposals)
        && let Some(progress) = host.death_returns_start_aura_entry(state, catalog, entry, &proposals)?
    {
        return Ok(progress);
    }
    let progress = host.events_prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_zone_change(host, state, catalog, entry, Some(path), progress)
}

pub fn finish_zone_change(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    finish_zone_change_with_attachment(host, state, catalog, entry, path, progress, None)
}

pub fn finish_zone_change_with_attachment(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
    attachment: Option<OpaqueValue>,
) -> Result<EffectProgress, Error> {
    match progress {
        ZoneProgress::Complete(mut draft) => {
            let mut expected_reanimation = None;
            if let Some(path) = path {
                let current = if !entry.reflexive_body.is_empty() {
                    reflexive_operation_at(entry,path)?
                } else {
                    host.path_operation_at(catalog,entry,path)?
                };
                if host.reanimation_is_followup_return(current) {
                    expected_reanimation = Some(host.reanimation_expected_arrival(
                        state, catalog, entry, current,
                    )?);
                }
                if let Operation::ReturnGraveyardAuraAttached { minimum_mana_value } = current {
                    return host.graveyard_aura_commit(state, catalog, entry, *minimum_mana_value, draft);
                }
                if matches!(current, Operation::SacrificeAllBattlefieldCreatures
                    | Operation::SacrificeOtherBattlefieldCreatures
                    | Operation::ApplyDelayedReferredObject {
                        action: np_card_program::artifacts::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
                    }) || (host.delayed_schedule_is_reanimation_departure(catalog, entry)
                        && matches!(current, Operation::ApplyDelayedReferredObject {
                            action: np_card_program::artifacts::instruction::DelayedFixedObjectAction::Sacrifice,
                        }))
                {
                    draft = host.draft_as_effect_sacrifice(draft).map_err(|error| effect_error(entry, error))?;
                }
                if matches!(current, Operation::SacrificeSource | Operation::SacrificeSourceByCurrentController
                    | Operation::SacrificeSourceAtAttackerCounterThreshold { .. }
                    | Operation::SacrificeSourceUnlessEscaped
                    | Operation::SacrificeSourceForLandSearch { .. }
                    | Operation::SacrificeSourceForTokens { .. } | Operation::CumulativeUpkeepLife { .. } | Operation::CumulativeUpkeepAddMana { .. }
                    | Operation::CumulativeUpkeepObjects { .. } | Operation::CumulativeUpkeepUnits { .. }) {
                    let source = entry.object.source.ok_or_else(|| invalid_state("missing sacrifice source"))?;
                    let controller = if matches!(current, Operation::SacrificeSourceByCurrentController) {
                        state.object(source).map_err(|error| effect_error(entry, error))?.controller
                    } else {
                        entry.object.controller
                    };
                    host.draft_mark_source_sacrifice(&mut draft, source, controller)
                        .map_err(|error| effect_error(entry,error))?;
                }
            }
            let mut demands = if !entry.reflexive_body.is_empty()
                && matches!(entry.reflexive_body.as_slice(), [Operation::ReflexiveTrigger { body, .. }]
                    if matches!(body.as_slice(), [Operation::ExileDistinctControllerTargets]
                        | [Operation::ReturnToHand { target: 0 }]))
            {
                Default::default()
            } else {
                host.zone_results_departure_demands(catalog, entry, path)?
            };
            let mut draft = draft;
            if let Some(path) = path {
                let authored = if entry.reflexive_body.is_empty() {
                    host.path_operation_at(catalog, entry, path)?
                } else {
                    reflexive_operation_at(entry, path)?
                };
                if matches!(authored, Operation::ExileOwnGraveyardPermanentForPlay) {
                    let [Target::Object { object }] = entry.object.targets.as_slice() else {
                        return Err(invalid_state("graveyard play exile lost its declared permanent"));
                    };
                    demands.entry(*object).or_default();
                }
                if matches!(authored, Operation::AirbendTargets { .. }) {
                    for object in host.draft_physical_battlefield_exile_departures(&draft) {
                        demands.entry(object).or_default();
                    }
                }
                if matches!(authored, Operation::SacrificeSourceUnlessCastWith { .. }) {
                    let source = entry.object.source.ok_or_else(|| invalid_state("missing sacrificed source"))?;
                    host.draft_mark_source_sacrifice(&mut draft, source, entry.object.controller)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
            let arrivals = if let Some(prepared) = attachment
                && host.draft_enters_battlefield_attached(&draft, &prepared)
            {
                vec![host.events_commit_zone_change_attached_opaque(state, catalog, draft, prepared)
                    .map_err(|error| effect_error(entry, error))?]
            } else {
                host.events_commit_zone_change_with_demands(state, catalog, draft, demands)
                    .map_err(|error| effect_error(entry, error))?
            };
            if let Some(path) = path {
                let resolved_operation = if !entry.reflexive_body.is_empty() {
                    reflexive_operation_at(entry, path)?
                } else {
                    host.path_operation_at(catalog, entry, path)?
                };
                if let Some(reflexive) = resolved_operation.source_sacrifice_search() {
                    let [arrival] = arrivals.as_slice() else {
                        return Err(invalid_state("land-search reflexive trigger lost its single sacrifice"));
                    };
                    if Some(arrival.previous) != entry.object.source
                        || !host.events_occurrences_is_source_sacrifice_event(
                            state, arrival.event, arrival.previous, entry.object.controller,
                        )
                    {
                        return Err(invalid_state("land-search reflexive trigger changed its sacrifice receipt"));
                    }
                    return Ok(completed(enqueue_reflexive_after(host, 
                        state, catalog, entry, &reflexive, Some(arrival.event),
                    )?));
                }
                match resolved_operation {
                    Operation::ReanimateOwnCreatureWithRider {
                        rider: np_card_program::artifacts::instruction::ReanimateCreatureRider::LegendaryKeywordChoice,
                    } => {
                        return host.reanimation_riders_choose_returned_creature_counter(state, entry, &arrivals);
                    }
                    Operation::ReanimateOwnCreatureWithRider { rider } => {
                        host.reanimation_riders_finish(state, catalog, entry, *rider, &arrivals)?;
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::AirbendTargets { .. } => {
                        host.airbend_publish_permissions(state, entry, &arrivals)?;
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::SacrificeSourceForTokens { token, count } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("token result lost its single source sacrifice"));
                        };
                        if Some(arrival.previous) != entry.object.source
                            || !host.events_occurrences_is_source_sacrifice_event(
                                state, arrival.event, arrival.previous, entry.object.controller,
                            )
                        {
                            return Err(invalid_state("token result changed its source sacrifice receipt"));
                        }
                        return create_token_for(host, 
                            state, catalog, entry, token, *count, None, false, false, None,
                        );
                    }
                    Operation::Haunt { target } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("haunt lost its exact movement"));
                        };
                        let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target)) else {
                            return Err(invalid_state("haunt lost its original creature target"));
                        };
                        let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { event, .. } = entry.trigger_context else {
                            return Err(invalid_state("haunt lost its original death receipt"));
                        };
                        return Ok(completed(host.events_haunt_record_link(state, event, arrival, *object)
                            .map_err(|error| effect_error(entry, error))?));
                    }
                    Operation::ExileDeathForReflexive { result } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("self-death exile lost its exact movement"));
                        };
                        if arrival.destination != Zone::Exile {
                            return Ok(completed(false));
                        }
                        let trigger = result.trigger();
                        return Ok(completed(enqueue_reflexive_after(host, 
                            state, catalog, entry, &trigger, Some(arrival.event),
                        )?));
                    }
                    Operation::ReturnElfCardAndGainPowerLife { .. }
                    | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. } => {
                        return Ok(completed(host.zone_results_apply_movement_life_result(
                            state, catalog, entry, resolved_operation, &arrivals,
                        )?));
                    }
                    Operation::ReanimateSmallGraveyardCreaturesThenCounter => {
                        let legs: Vec<_> = arrivals.iter()
                            .filter(|arrival| arrival.destination == Zone::Battlefield)
                            .map(|arrival| ResolvedCounterLeg {
                                object: arrival.object, counter: CounterKind::PlusOnePlusOne,
                                direction: CounterDirection::Place, amount: 1,
                                cause: Some(arrival.event),
                            }).collect();
                        if !legs.is_empty() {
                            commit_counter_legs(host, state, catalog, entry, legs)?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReanimateDeathArrivalAndAttachEquipment => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("death equipment return lost its exact movement"));
                        };
                        if arrival.destination == Zone::Battlefield
                            && let Some(equipment) = host.bindings_live_battlefield_source(state, entry)
                        {
                            host.modifiers_attach_equipment(
                                state, catalog, entry, equipment, arrival.object,
                                AttachmentPurpose::Effect,
                            )?;
                        }
                        return Ok(completed(true));
                    }
                    Operation::BounceForPowerCounters => {
                        let (object, power) = host.choose_option_chosen_creature(state, entry)?;
                        if let [arrival] = arrivals.as_slice()
                            && arrival.previous == object
                            && let Some(source) = host.bindings_live_battlefield_source(state, entry)
                            && let Some(amount) = power.filter(|value| *value > 0)
                        {
                            place_counters(host, state, catalog, entry, source, CounterKind::PlusOnePlusOne, amount as u32)?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReanimateAttacking => {
                        let [arrival] = arrivals.as_slice()
                            else { return Err(invalid_state("Expected one attacking entry")); };
                        if arrival.destination == Zone::Battlefield {
                            let (combat, aim) = host.choose_option_chosen_attack(state, catalog, entry, arrival.previous)?;
                            host.combat_commit_attacking_entry(state, catalog, EnteringAttack {
                                controller: entry.object.controller,
                                arrival: arrival.object, arrival_event: arrival.event,
                                combat, aim: EntryAim::Chosen(aim),
                            }).map_err(|error| effect_error(entry, error))?;
                        }
                        return Ok(completed(true));
                    }
                    Operation::ExileGraveyardGroupForCopies { copies } => {
                        return host.tokens_copy_committed_graveyard_exiles(state, catalog, entry, &arrivals, *copies);
                    }
                    Operation::ExileGraveyardGroupForClue { token } => {
                        return host.zone_results_clue_after_graveyard_exile(state, catalog, entry, &arrivals, token);
                    }
                    Operation::ExileGraveyardGroupWithLife { outcome } => {
                        return host.zone_results_life_after_graveyard_exile(state, catalog, entry, &arrivals, *outcome);
                    }
                    Operation::ExileSameGraveyardThenDrain => {
                        return host.zone_results_drain_after_creature_exile(state, catalog, entry, &arrivals);
                    }
                    Operation::PutGraveyardTargetsInLibrary {
                        scope: np_card_program::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer, ..
                    } => {
                        let player = host.put_graveyard_targets_in_library_announced_player(entry)?;
                        let event = arrivals.first().map(|arrival| arrival.event).or_else(|| cause(entry));
                        host.events_shuffle_library_for_effect(state, player, event)
                            .map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::ShuffleTargetIntoOwnerLibrary { target } => {
                        let has_reveal_followup = path.children().is_empty()
                            && current_instruction(host, catalog, entry)?.is_some_and(|current| {
                                path.root()
                                    .checked_add(1)
                                    .and_then(|next| current.body.get(next))
                                    .is_some_and(|op| {
                                        matches!(
                                            op,
                                            Operation::RevealLibraryTopFor {
                                                recipient: RecipientRef::TargetOwner { slot },
                                            } if slot == target
                                        )
                                    })
                            });
                        if has_reveal_followup {
                            return Ok(EffectProgress::CompleteWithReceipt {
                                outcome: InstructionOutcome::Applied,
                                receipt: host.target_reveal_commit_target_shuffle(
                                    state, catalog, entry, path, &arrivals,
                                )?,
                            });
                        }
                        let Some(Target::Object { object }) =
                            entry.object.targets.get(usize::from(*target))
                        else {
                            return Err(invalid_state(
                                "library shuffle has no exact announced target",
                            ));
                        };
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state(
                                "library shuffle expects one committed departure",
                            ));
                        };
                        if arrival.previous != *object || arrival.departure.object != *object {
                            return Err(invalid_state(
                                "library shuffle names a different committed departure",
                            ));
                        }
                        host.events_shuffle_library_for_effect(
                            state,
                            arrival.departure.owner,
                            Some(arrival.event),
                        )
                        .map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::MoveSourceToOwnerZone {
                        destination: Zone::Library,
                        position: Some(np_rules_state_data::state::LibraryPosition::Shuffle),
                    } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("resumed source shuffle lost its single movement"));
                        };
                        if Some(arrival.previous) != entry.object.source {
                            return Err(invalid_state("resumed shuffle lost its source"));
                        }
                        host.events_shuffle_library_for_effect(state, arrival.departure.owner, Some(arrival.event))
                            .map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::MoveEnchantedCreature {
                        destination: Zone::Library,
                        position: Some(np_rules_state_data::state::LibraryPosition::Shuffle),
                    } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("enchanted shuffle lost its single movement"));
                        };
                        host.events_shuffle_library_for_effect(
                            state, arrival.departure.owner, Some(arrival.event),
                        ).map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::MoveEventCardToOwnerZone {
                        destination: Zone::Library,
                        position: Some(np_rules_state_data::state::LibraryPosition::Shuffle),
                        ..
                    } => {
                        if let [arrival] = arrivals.as_slice()
                            && arrival.destination == Zone::Library
                        {
                            host.events_shuffle_library_for_effect(
                                state,
                                arrival.departure.owner,
                                Some(arrival.event),
                            )
                            .map_err(|error| effect_error(entry, error))?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedWithSubtypeDraw { subtypes } => {
                        let source = entry.object.source.ok_or_else(|| invalid_state("subtype return lost its source"))?;
                        state.drain_exile_links_for_source(source, np_rules_state_data::state::ExileLinkLifetime::LinkedSourceEffect);
                        if host.linked_exile_committed_subtype_draw(state, entry, subtypes)? {
                            return host.draws_start(state, catalog, entry, entry.object.controller, 1);
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedWithFirstStrike => {
                        host.linked_exile_grant_arrival_keyword(state, catalog, entry, &arrivals, Keyword::FirstStrike)?;
                        let source = entry.object.source
                            .ok_or_else(|| invalid_state("first-strike return lost its source"))?;
                        state.drain_exile_links_for_source(source, np_rules_state_data::state::ExileLinkLifetime::LinkedSourceEffect);
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnDelayedLinkedCohort { arrival } => {
                        if *arrival == np_card_program::artifacts::instruction::LinkedBlinkArrival::Haste {
                            host.linked_exile_grant_arrival_keyword(state, catalog, entry, &arrivals, Keyword::Haste)?;
                        }
                        let source = entry.object.source
                            .ok_or_else(|| invalid_state("linked cohort return lost its source"))?;
                        state.drain_exile_links_for_source(source, np_rules_state_data::state::ExileLinkLifetime::LinkedSourceEffect);
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedExiledWithSubtypeCounter { subtype, counter } => {
                        host.linked_exile_finish_subtype_counter_return(
                            state, catalog, entry, &arrivals, subtype, counter,
                        )?;
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedExiled {
                        lifetime,
                        entry_counters,
                        ..
                    } => {
                        if !entry_counters.is_empty() {
                            host.linked_exile_place_return_entry_counters(
                                state, catalog,
                                &arrivals,
                                entry_counters,
                                cause(entry),
                            )?;
                        }
                        if let Some(source) = entry.object.source {
                            let _ = state.drain_exile_links_for_source(source, *lifetime);
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::GrantCastPermission {
                        grant: np_card_program::artifacts::instruction::CastPermissionGrant::LinkedSubtypeDeathCast {
                            phase: np_card_program::artifacts::instruction::LinkedDeathCastPhase::Exile,
                            ..
                        },
                    } => {
                        if let Some(source) = entry.object.source
                            && !arrivals.is_empty()
                        {
                            host.state_bind_card_exile_links(state, 
                                    source,
                                    np_rules_state_data::state::ExileLinkLifetime::LinkedSourceEffect,
                                    &arrivals,
                                )
                                .map_err(|error| effect_error(entry, error))?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ExileOwnGraveyardPermanentForPlay => {
                        let [arrival] = arrivals.as_slice() else { return Ok(completed(false)); };
                        if arrival.destination != Zone::Exile {
                            return Ok(completed(false));
                        }
                        let proof = host.events_publish_own_graveyard_permanent_play(
                            state, entry.object.controller, arrival,
                        ).map_err(|error| effect_error(entry, error))?;
                        host.state_bank_play_permissions(state, &proof).map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::LinkedExileSetup { lifetime, .. } => {
                        let applied = host.linked_exile_commit_linked_exile_setup(
                            state, entry, *lifetime, &arrivals,
                        )?;
                        return Ok(completed(applied));
                    }
                    Operation::UnearthSource => {
                        let [arrival] = arrivals.as_slice() else {
                            return Ok(completed(false));
                        };
                        if arrival.destination == Zone::Battlefield {
                            host.state_commit_permanent_status_change(state, 
                                    arrival.object,
                                    PermanentStatusChange::Unearth,
                                )
                                .map_err(|error| effect_error(entry, error))?;
                            let due_turn = host.copy_transform_token_cleanup_due_turn(
                                state,
                                np_card_program::artifacts::instruction::TokenCleanup::ExileAtEndStep,
                            );
                            let live: Vec<SeatId> = state
                                .players()
                                .iter()
                                .filter(|player| player.in_game)
                                .map(|player| player.id)
                                .collect();
                            host.scheduler_schedule_end_cleanup(state, arrival.object, entry.object.controller, due_turn, np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind::TokenExileAtEndStep, &live)
                                .map_err(|error| effect_error(entry, error))?;
                            return Ok(completed(true));
                        }
                        return Ok(completed(false));
                    }
                    Operation::ReanimateWithFollowup { .. }
                    | Operation::ReanimateControllerGraveyardTop { .. } => {
                        let expected = expected_reanimation.ok_or_else(|| invalid_state(
                            "reanimation lost its original graveyard proposal",
                        ))?;
                        return host.reanimation_finish(
                            state, catalog, entry, path, resolved_operation, expected, &arrivals,
                        );
                    }
                    Operation::ReanimateThenGainToughness => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("reanimation requires one exact disposition"));
                        };
                        host.zone_results_gain_returned_toughness(
                            state, catalog, entry.object.controller, arrival,
                        ).map_err(|error| effect_error(entry, error))?;
                    }
                    Operation::MovePublicZoneSetWithFollowup {
                        selection,
                        followup,
                    } => {
                        return apply_public_zone_followup(host, 
                            state, catalog, entry, selection, followup, &arrivals,
                        );
                    }
                    _ => {}
                }
            }
            Ok(EffectProgress::Complete(InstructionOutcome::Applied))
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Zone { continuation },
        )),
    }
}

pub fn adapt_hand_inspection_progress(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    _catalog: &Catalog,
    entry: &StackEntry,
    progress: HandInspectionProgress,
) -> Result<EffectProgress, Error> {
    host.hand_inspection_apply_side_effects(state, entry, &progress)?;
    match progress {
        HandInspectionProgress::Complete { applied, .. } => Ok(completed(applied)),
        HandInspectionProgress::PendingRequest { request, .. } => {
            Ok(pending_effect(entry, PendingInstruction::HandInspection { request }))
        }
        HandInspectionProgress::PendingMove { request, .. } => {
            Ok(pending_effect(entry, PendingInstruction::HandInspectionMove { request }))
        }
    }
}

pub fn adapt_target_library_inspection_progress(
    entry: &StackEntry,
    progress: TargetLibraryInspectionProgress,
) -> Result<EffectProgress, Error> {
    use TargetLibraryInspectionProgress;
    match progress {
        TargetLibraryInspectionProgress::Complete { applied } => Ok(completed(applied)),
        TargetLibraryInspectionProgress::PendingRequest { request } => Ok(pending_effect(
            entry,
            PendingInstruction::TargetLibraryInspection { request },
        )),
        TargetLibraryInspectionProgress::PendingMove { request } => Ok(pending_effect(
            entry,
            PendingInstruction::TargetLibraryInspectionMove { request },
        )),
    }
}

pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

pub fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

/// Resolve receivers, snapshot the model's Layer 1a copiable values via
/// `CopyValues::from_snapshot`, apply any CR 707.9 exception / nonlegendary
/// override, and validate the resulting patch before Layer 1a registration.
pub fn execute_copy_until_end_of_turn(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: &TemporaryCopyScope,
    duration: np_card_program::layer_spec::Duration,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "copy_until_end_of_turn requires artifact schema 6",
        ));
    }
    scope.validate()?;
    if duration != np_card_program::layer_spec::Duration::UntilEndOfTurn {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            format!("copy_until_end_of_turn does not support duration {duration:?}"),
        ));
    }

    let (model_slot, require_graveyard_model, copy_exception, remove_legendary) = match scope {
        TemporaryCopyScope::SourceFromTarget {
            model,
            copy_exception,
        } => (*model, false, copy_exception.as_ref(), false),
        TemporaryCopyScope::SourceFromGraveyardTarget {
            model,
            copy_exception,
        } => (*model, true, copy_exception.as_ref(), false),
        TemporaryCopyScope::TargetFromTarget { model, .. } => (*model, false, None, false),
        TemporaryCopyScope::OtherControlledCreaturesNonlegendary { model } => {
            (*model, false, None, true)
        }
        TemporaryCopyScope::AllOtherCreatures { model } => (*model, false, None, false),
        TemporaryCopyScope::AllOtherCreaturesNonlegendary { model } => (*model, false, None, true),
        TemporaryCopyScope::OtherControlledArtifacts { model } => (*model, false, None, false),
    };

    let Some(bound_model) =
        host.bindings_current_bound_target(state, entry, usize::from(model_slot))?
    else {
        return Ok(completed(false));
    };
    let model_obj = object_operand(Some(bound_model))?;
    let (model_def_id, model_face_down, model_zone, model_phased_out) = match state.object(model_obj)
    {
        Ok(card) => (
            card.definition.clone(),
            card.face_down,
            card.zone,
            card.phased_out,
        ),
        Err(_) => return Ok(completed(false)),
    };
    let model_legal = if require_graveyard_model {
        model_zone == Zone::Graveyard
    } else {
        model_zone == Zone::Battlefield && !model_phased_out
    };
    if !model_legal {
        return Ok(completed(false));
    }
    if model_face_down {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy_until_end_of_turn does not support copying face-down objects",
        ));
    }

    let receivers: Vec<ObjectRef> = match scope {
        TemporaryCopyScope::SourceFromTarget { .. }
        | TemporaryCopyScope::SourceFromGraveyardTarget { .. } => {
            host.bindings_live_battlefield_source(state, entry)
                .into_iter()
                .collect()
        }
        TemporaryCopyScope::TargetFromTarget { receiver, .. } => {
            let Some(bound_receiver) =
                host.bindings_current_bound_target(state, entry, usize::from(*receiver))?
            else {
                return Ok(completed(false));
            };
            let receiver_obj = object_operand(Some(bound_receiver))?;
            if state
                .object(receiver_obj)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                vec![receiver_obj]
            } else {
                Vec::new()
            }
        }
        TemporaryCopyScope::OtherControlledCreaturesNonlegendary { .. }
        | TemporaryCopyScope::AllOtherCreatures { .. }
        | TemporaryCopyScope::AllOtherCreaturesNonlegendary { .. }
        | TemporaryCopyScope::OtherControlledArtifacts { .. } => {
            let candidates: Vec<ObjectRef> = state
                .battlefield()
                .filter(|card| !card.phased_out)
                .map(|card| card.reference())
                .collect();
            let mut matched = Vec::new();
            for obj in candidates {
                if obj == model_obj {
                    continue;
                }
                let Some(facts) = host.layers_current_characteristics(state, catalog, obj)? else {
                    continue;
                };
                let matches_scope = match scope {
                    TemporaryCopyScope::OtherControlledCreaturesNonlegendary { .. } => {
                        facts.controller == entry.object.controller
                            && facts.has_type(CardType::Creature)
                    }
                    TemporaryCopyScope::AllOtherCreatures { .. }
                    | TemporaryCopyScope::AllOtherCreaturesNonlegendary { .. } => {
                        facts.has_type(CardType::Creature)
                    }
                    TemporaryCopyScope::OtherControlledArtifacts { .. } => {
                        facts.controller == entry.object.controller
                            && facts.has_type(CardType::Artifact)
                    }
                    _ => false,
                };
                if matches_scope {
                    matched.push(obj);
                }
            }
            matched
        }
    };
    if receivers.is_empty() {
        return Ok(completed(false));
    }

    let Some(model_def) = catalog.card(&model_def_id) else {
        return Err(invalid_state(
            "copy_until_end_of_turn model definition is missing",
        ));
    };
    let Some(model_facts) = host.layers_current_characteristics(state, catalog, model_obj)? else {
        return Ok(completed(false));
    };
    let mut supertypes = Vec::new();
    if model_facts.legendary {
        supertypes.push("Legendary".to_owned());
    }
    if model_facts.basic {
        supertypes.push("Basic".to_owned());
    }
    if model_facts.snow {
        supertypes.push("Snow".to_owned());
    }
    if model_facts.world {
        supertypes.push("World".to_owned());
    }
    let snapshot = TextBoxSnapshot {
        name: model_facts.name,
        additional_rules_names: Vec::new(),
        text: String::new(),
        executable_text: String::new(),
        display_only: false,
        abilities: model_def.abilities.iter().map(|ab| ab.id.clone()).collect(),
        mana_value: model_facts.mana_value.map(i64::from),
        colors: model_facts.colors,
        supertypes,
        card_types: model_facts.types,
        subtypes: model_facts.subtypes,
        power: model_facts.power,
        toughness: model_facts.toughness,
    };
    let mut copy_values = host.layers_copyvalues_from_snapshot(&snapshot);
    if let Some(exception) = copy_exception {
        host.copy_values_apply_exception(&mut copy_values, exception)?;
    }
    if remove_legendary {
        if let Some(supertypes) = &mut copy_values.supertypes {
            supertypes.retain(|supertype| !supertype.eq_ignore_ascii_case("legendary"));
        }
    }
    host.copy_values_validate(&copy_values)?;

    Ok(completed(host.layers_add_copy_values_for_duration(
        state,
        catalog,
        &receivers,
        copy_values,
        duration,
    )?))
}

pub fn commit_counter_legs(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    legs: Vec<ResolvedCounterLeg>,
) -> Result<bool, Error> {
    if legs.is_empty() {
        return Ok(false);
    }
    let prepared =
        host.events_prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    let receipts = host.events_commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(!receipts.is_empty())
}

pub fn place_counters(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: ObjectRef,
    kind: CounterKind,
    count: u32,
) -> Result<(), Error> {
    if count == 0 {
        return Ok(());
    }
    commit_counter_legs(host, 
        state,
        catalog,
        entry,
        vec![ResolvedCounterLeg {
            object: subject,
            counter: kind,
            direction: CounterDirection::Place,
            amount: count,
            cause: None,
        }],
    )?;
    Ok(())
}

/// Read the exact entrant or source, preserving signed power for comparisons.
/// A later incarnation must never receive the counters or supply its new stats.
pub fn entry_stats(host: &dyn EffectsDispatchHost, 
    state: &State, catalog: &Catalog, object: ObjectRef,
) -> Result<(i32, i32), Error> {
    let live = host.layers_current_characteristics(state, catalog, object)?;
    let facts = live.as_ref().filter(|facts| facts.zone == Zone::Battlefield)
        .or_else(|| host.events_departure(state, object).and_then(|receipt| receipt.effective()))
        .ok_or_else(|| invalid_state("entry statistic lacks a live object or its sealed departure"))?;
    Ok((facts.power.unwrap_or(0), facts.toughness.unwrap_or(0)))
}

pub fn entrant_power_subject(host: &dyn EffectsDispatchHost, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> {
    let occurrence = entry.trigger_occurrence.ok_or_else(|| invalid_state("entry lacks a receipt"))?;
    let entrant = match entry.trigger_context {
        np_rules_state_data::events::occurrences::TriggerContext::Entry { permanent } => permanent,
        np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } if event == occurrence.cause => subject,
        _ => return Err(invalid_state("entry power needs a single entry occurrence")),
    };
    if !matches!(host.events_event_at(state, occurrence.cause).map(|row| &row.kind),
        Some(EventKind::ZoneChanged {
            to: Some(object), destination: Zone::Battlefield, ..
        }) if *object == entrant)
    {
        return Err(invalid_state("entry power receipt names another permanent"));
    }
    Ok(entrant)
}

pub fn resolve_entrant_power(host: &dyn EffectsDispatchHost, 
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    effect: np_card_program::artifacts::instruction::EntrantPowerEffect, target: Option<Target>,
) -> Result<EffectProgress, Error> {
    use np_card_program::artifacts::instruction::EntrantPowerEffect;
    let entrant = entrant_power_subject(host, state, entry)?;
    let live = |object| state.object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
    if effect == EntrantPowerEffect::CountersEqualPower && !live(entrant) {
        return Ok(completed(false));
    }
    let (power, toughness) = entry_stats(host, state, catalog, entrant)?;
    let (object, amount) = match effect {
        EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters if power >= 3 => {
            return host.draws_start(state, catalog, entry, entry.object.controller, 1);
        }
        EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters => (entrant, 2),
        EntrantPowerEffect::OpponentLosesStatDifference => {
            let Some(Target::Player { seat }) = target else {
                return Err(invalid_state("entrant stat difference lost its opponent"));
            };
            if seat == entry.object.controller {
                return Err(invalid_state("entrant stat difference cannot affect the controller"));
            }
            let amount = power.abs_diff(toughness);
            if amount == 0 { return Ok(completed(false)); }
            let source = host.bindings_source_facts(state, catalog, entry)?;
            let applied = host.events_lose_life(state, catalog, seat, amount, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?.is_some();
            return Ok(completed(applied));
        }
        EntrantPowerEffect::CountersEqualPower => (entrant, power.max(0) as u32),
        EntrantPowerEffect::CounterOnEntrantIfLessOtherwiseSource => {
            let source = entry.object.source.ok_or_else(|| invalid_state("power comparison lacks a source"))?;
            let (source_power, _) = entry_stats(host, state, catalog, source)?;
            (if power < source_power { entrant } else { source }, 1)
        }
    };
    if amount == 0 || !live(object) {
        return Ok(completed(false));
    }
    let prepared = host.events_prepare_resolved_counters_with_actor(
        state, vec![ResolvedCounterLeg {
            object, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place,
            amount, cause: cause(entry),
        }], Some(entry.object.controller),
    ).map_err(|error| effect_error(entry, error))?;
    let receipts = host.events_commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}

pub fn live_graft_source_has_plus_one_counter(state: &State, source: ObjectRef) -> bool {
    state.object(source).is_ok_and(|card| {
        card.zone == Zone::Battlefield
            && !card.phased_out
            && card
                .counters
                .get(CounterKind::PlusOnePlusOne.name())
                .copied()
                .unwrap_or(0)
                > 0
    })
}

pub fn is_live_battlefield_object(state: &State, object: ObjectRef) -> bool {
    state
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
}

pub fn source_departure_counter_receipt<'a>(host: &'a dyn EffectsDispatchHost, 
    state: &'a State,
    entry: &StackEntry,
    death_only: bool,
) -> Result<&'a np_rules_state_data::events::DepartureReceipt, Error> {
    let np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid_state("death counters require the triggering zone change"));
    };
    host.events_departure(state, subject)
        .filter(|proof| entry.object.source == Some(subject)
            && proof.event == event
            && proof.before.object == subject
            && proof.before.origin == Zone::Battlefield
            && (!death_only || proof.destination == Zone::Graveyard))
        .ok_or_else(|| invalid_state("death counters lost the original battlefield departure"))
}

pub fn source_death_counter_amount(host: &dyn EffectsDispatchHost, state: &State, entry: &StackEntry, counter: CounterKind) -> Result<u32, Error> {
    let receipt = source_departure_counter_receipt(host, state, entry, true)?;
    if !entry.trigger_occurrence.is_some_and(|trigger| trigger.cause == receipt.event)
        || receipt.before.controller != entry.object.controller
    {
        return Err(invalid_state("death counter draw lost its controller or committed death receipt"));
    }
    Ok(receipt.counters_before().and_then(|counters| counters.get(host.events_counter_name(counter)))
        .copied().unwrap_or(0))
}

pub fn place_source_death_counters(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: ObjectRef,
    death_only: bool,
) -> Result<EffectProgress, Error> {
    let receipt = source_departure_counter_receipt(host, state, entry, death_only)?;
    if !is_live_battlefield_object(state, destination) {
        return Ok(completed(false));
    }
    // Empty counter maps are deliberately omitted by capture_batch.
    let Some(snapshot) = receipt.counters_before() else {
        return Ok(completed(false));
    };
    let mut legs = Vec::new();
    for (name, &amount) in snapshot {
        if amount == 0 {
            continue;
        }
        let counter = CounterKind::for_name(name)
            .ok_or_else(|| invalid_state("unsupported counter in death snapshot"))?;
        legs.push(ResolvedCounterLeg {
            object: destination,
            counter,
            direction: CounterDirection::Place,
            amount,
            cause: cause(entry),
        });
    }
    if legs.is_empty() {
        return Ok(completed(false));
    }
    let prepared = host.events_prepare_resolved_counters_with_actor(
        state, legs, Some(entry.object.controller),
    ).map_err(|error| effect_error(entry, error))?;
    let receipts = host.events_commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}

pub fn modular_source_plus_one_counters(host: &dyn EffectsDispatchHost, state: &State, source: ObjectRef) -> u32 {
    if let Some(counters_before) =
        host.events_departure(state, source).and_then(|receipt| receipt.counters_before())
    {
        return counters_before
            .get(CounterKind::PlusOnePlusOne.name())
            .copied()
            .unwrap_or(0);
    }
    state
        .object_lki(source)
        .ok()
        .and_then(|lki| lki.counters.get(CounterKind::PlusOnePlusOne.name()).copied())
        .unwrap_or(0)
}

pub fn is_live_battlefield_artifact_creature(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
) -> Result<bool, Error> {
    if !state
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    {
        return Ok(false);
    }
    Ok(host.layers_current_characteristics(state, catalog, object)
        .map_err(|error| effect_error(entry, error))?
        .is_some_and(|facts| {
            facts.has_type(CardType::Artifact) && facts.has_type(CardType::Creature)
        }))
}

pub fn committed_cast_has_all_colors(host: &dyn EffectsDispatchHost, state: &State, entry: &StackEntry) -> Result<bool, Error> {
    let np_rules_state_data::events::occurrences::TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state("all-colors token lacks a committed cast occurrence"));
    };
    let occurrence = entry.trigger_occurrence.ok_or_else(||
        invalid_state("all-colors token lacks a trigger receipt"))?;
    let Some(EventKind::SpellCast { seat, source, facts: Some(facts), .. }) =
        host.events_event_at(state, occurrence.cause).map(|event| &event.kind)
    else {
        return Err(invalid_state("all-colors token lacks its cast characteristics"));
    };
    if *seat != caster || caster != entry.object.controller || *source != spell
        || facts.reference != spell || facts.controller != caster
    {
        return Err(invalid_state("all-colors token changed its triggering spell or caster"));
    }
    Ok([ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green]
        .into_iter().all(|color| facts.colors.contains(&color)))
}

pub fn remove_all_counters(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    counter: Option<CounterKind>,
) -> Result<bool, Error> {
    let targets = host.layers_select_battlefield(state, catalog, predicate, match_context(entry))?;
    remove_counters_from_objects(host, state, catalog, entry, targets, counter)
}

pub fn remove_counters_from_objects(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: impl IntoIterator<Item = ObjectRef>,
    counter: Option<CounterKind>,
) -> Result<bool, Error> {
    let mut legs = Vec::new();
    for obj in targets {
        let Ok(card) = state.object(obj) else {
            continue;
        };
        for (name, &count) in &card.counters {
            if count == 0 {
                continue;
            }
            if let Some(kind) = CounterKind::for_name(name)
                && counter.is_none_or(|only| only == kind)
            {
                legs.push(ResolvedCounterLeg {
                    object: obj,
                    counter: kind,
                    direction: CounterDirection::Remove,
                    amount: count,
                    cause: None,
                });
            }
        }
    }
    commit_counter_legs(host, state, catalog, entry, legs)
}

pub fn create_token_fight_opponents(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
) -> Result<EffectProgress, Error> {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_any: vec![CardType::Creature],
        ..Default::default()
    };
    let opponents = host.layers_select_battlefield(state, catalog, &predicate, match_context(entry))?;
    if opponents.is_empty() {
        return Ok(completed(false));
    }
    let count = u32::try_from(opponents.len())
        .map_err(|_| invalid_state("too many opponent creatures for fight cohort"))?;
    let created = host.tokens_create(
        state,
        catalog,
        entry,
        token,
        entry.object.controller,
        count,
        false,
    )?;
    let pairs: Vec<(ObjectRef, ObjectRef)> =
        created.into_iter().zip(opponents).collect();
    let proposals =
        host.combat_creature_damage_prepare_fight_cohort(state, catalog, &pairs)?;
    if proposals.is_empty() {
        return Ok(completed(false));
    }
    let progress = host.events_prepare_damage_with_catalog(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?;
    finish_damage(host, state, catalog, entry, progress)
}

pub fn place_explore_counter(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: ObjectRef,
) -> Result<(), Error> {
    commit_counter_legs(host, 
        state,
        catalog,
        entry,
        vec![ResolvedCounterLeg {
            object: subject,
            counter: CounterKind::PlusOnePlusOne,
            direction: CounterDirection::Place,
            amount: 1,
            cause: cause(entry),
        }],
    )?;
    Ok(())
}

pub fn explore_source(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    let actor = state
        .object(source)
        .map_err(|error| effect_error(entry, error))?
        .controller;
    if !state
        .player(actor)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(false);
    }
    let top = host.state_scry_candidates(state, actor, 1)
        .map_err(|error| effect_error(entry, error))?;
    let Some(&top_card) = top.first() else {
        // CR 701.44b: exploring with an empty library puts a +1/+1 counter on the creature.
        place_explore_counter(host, state, catalog, entry, source)?;
        return Ok(true);
    };
    host.events_publish_selected_library_reveal(state, actor, &top, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let is_land = {
        let card = state
            .object(top_card)
            .map_err(|error| effect_error(entry, error))?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("explored card lacks its immutable definition"))?;
        definition.has_type(CardType::Land)
    };
    if is_land {
        // CR 701.44a: put the revealed land into hand as a zone move, not a draw.
        let proposal = ZoneProposal::for_object(state, top_card, Zone::Hand, None)
            .map_err(|error| effect_error(entry, error))?;
        let ZoneProgress::Complete(draft) = host.events_prepare_zone_with_options(
            state,
            catalog,
            vec![proposal],
            np_rules_state_data::events::ZoneOptions::default(),
        )
        .map_err(|error| effect_error(entry, error))?
        else {
            return Err(invalid_state(
                "library zone move encountered an unrepresented destination choice",
            ));
        };
        host.events_commit_zone_change_with_demands(
            state,
            catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .map_err(|error| effect_error(entry, error))?;
    } else {
        // Legacy Operation::Explore cannot suspend for the optional graveyard prompt;
        // use Operation::Library { instruction: LibraryInstruction::Explore { .. } }
        // for full CR 701.44a top-vs-graveyard selection.
        place_explore_counter(host, state, catalog, entry, source)?;
    }
    Ok(true)
}

pub fn verified_graveyard_exile_source(host: &dyn EffectsDispatchHost, state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    let source = entry.object.source?;
    let paid = entry.paid_cost.as_ref()?;
    if paid.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || paid.announced_source != source
    {
        return None;
    }
    let payment = host.paid_cost_departure_for_source(paid)?;
    if payment.object != source {
        return None;
    }
    let receipt = host.events_paid_departure(
        state,
        source,
        payment.departure_event,
        paid.payer,
        &paid.ability,
        payment.slot,
        np_rules_state_data::events::departures::PaidDepartureKind::Exile,
    )
    .ok()?;
    let expected_arrival = source.incarnation.checked_add(1)?;
    (receipt.before.object == source
        && receipt.before.origin == Zone::Graveyard
        && receipt.destination == Zone::Exile
        && receipt.arrival.id == source.id
        && receipt.arrival.incarnation == expected_arrival)
        .then_some(source)
}

pub fn create_token_copy(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: u8,
    amount: &AmountExpr,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<np_card_program::artifacts::instruction::TokenCleanup>,
    origin: CopySpecOrigin,
    copy_exception: Option<&np_card_program::artifacts::instruction::TokenCopyException>,
    temporary_keywords: &[Keyword],
    keyword_duration: Option<np_card_program::artifacts::instruction::TokenKeywordDuration>,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state("token copy requires artifact schema 6"));
    }
    let source = match origin {
        CopySpecOrigin::Source => {
            if let Some(live) = host.bindings_live_battlefield_source(state, entry) {
                live
            } else if matches!(amount, AmountExpr::Captured(np_card_program::artifacts::quantity::BoundAmountRef::PaidEntryCopyCount))
                && entry.object.source.and_then(|prior| host.events_departure(state, prior))
                    .is_some_and(|receipt| receipt.facts.ordinary_squad_source)
                && recipient.is_none() && !tapped && !attacking && cleanup.is_none()
                && copy_exception.is_none() && temporary_keywords.is_empty() && keyword_duration.is_none()
            {
                let count = host.amounts_magnitude(state, catalog, entry, amount)?;
                return Ok(completed(!host.tokens_copy_departed_squad(state, catalog, entry, count)?.is_empty()));
            } else if let Some(departed) = verified_graveyard_exile_source(host, state, entry) {
                departed
            } else {
                return Ok(completed(false));
            }
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(target_slot))?
            else {
                return Ok(completed(false));
            };
            object_operand(Some(bound))?
        }
        CopySpecOrigin::EventObject | CopySpecOrigin::SourceAttachment => {
            // `tokens::plan_token_copy` resolves the concrete source from
            // `entry.trigger_context` or `entry.object.source`'s attachment.
            entry
                .object
                .source
                .ok_or_else(|| invalid_state("copy_spec requires entry.object.source"))?
        }
    };
    let count = host.amounts_magnitude(state, catalog, entry, amount)?;
    if count == 0 {
        return Ok(completed(false));
    }
    let controllers = host.batch_token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() {
        return Ok(completed(false));
    }
    let mut created_any = false;
    for controller in controllers {
        let created = host.tokens_create_token_copy_extended(
            state,
            catalog,
            entry,
            source,
            controller,
            count,
            tapped,
            attacking,
            cleanup,
            origin,
            copy_exception,
            temporary_keywords,
            keyword_duration,
        )?;
        created_any |= !created.is_empty();
    }
    Ok(completed(created_any))
}

pub fn create_token_for(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<np_card_program::artifacts::instruction::TokenCleanup>,
) -> Result<EffectProgress, Error> {
    create_token_for_with_base_pt(host, 
        state, catalog, entry, token, count, recipient, tapped, attacking, cleanup, None,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn create_token_for_with_base_pt(host: &dyn EffectsDispatchHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<np_card_program::artifacts::instruction::TokenCleanup>,
    base_pt: Option<(i32, i32)>,
) -> Result<EffectProgress, Error> {
    if count == 0 {
        return Ok(completed(false));
    }
    if base_pt.is_none()
        && catalog.schema_version() >= 5
        && catalog
            .token(token)
            .is_some_and(np_card_program::artifacts::is_exact_ability_token)
    {
        let created = host.tokens_create_predefined_ability_tokens_with_flags(
            state, catalog, entry, token, recipient, count, tapped, attacking, cleanup,
        )?;
        return Ok(completed(!created.is_empty()));
    }
    let controllers = host.batch_token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() {
        return Ok(completed(false));
    }
    let mut created_any = false;
    for controller in controllers {
        let created = host.tokens_create_with_flags_and_base_pt(
            state, catalog, entry, token, controller, count, tapped, attacking, cleanup, false,
            base_pt,
        )?;
        created_any |= !created.is_empty();
    }
    Ok(completed(created_any))
}

/// Execute an instruction with no outstanding decision. A suspended instruction
/// remains on the same scheduler cursor until resumed through `resume_instruction`.
pub fn has_terminal_source_move(tail: &[Operation]) -> bool {
    matches!(tail,
        [Operation::MoveSourceToOwnerZone {
            destination: Zone::Library,
            position: Some(np_rules_state_data::state::LibraryPosition::Shuffle | np_rules_state_data::state::LibraryPosition::Bottom),
        }] | [Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }]
            | [Operation::EncodeCipher]
    )
}

/// Recover the committed departure for a spell's last self-move instruction.
/// The scheduler calls this only after successful resolution.
pub fn terminal_source_arrival(host: &dyn EffectsDispatchHost, 
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<ZoneArrival>, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::Spell
        || entry.is_copy || !entry.targets_checked || entry.instruction == 0
    {
        return Ok(None);
    }
    let Some(source) = entry.object.source else { return Ok(None) };
    if state.object(source).is_ok() { return Ok(None); }
    let mut before = entry.clone();
    before.instruction -= 1;
    let Some(current) = current_instruction(host, catalog, &before)? else { return Ok(None) };
    let named_fallback = match current.body {
        [root @ Operation::Conditional {
            condition: np_card_program::artifacts::instruction_path::EffectCondition::NamedHandCastAfterAnother { name },
            ..
        }] if current.path.root() == 0
            && resolution_ability(host, catalog, entry)?
                .is_some_and(|ability| host.admission_is_named_hand_cast_win(ability, root)) =>
        {
            !host.spell_names_named_hand_cast_after_another(state, entry, name)?
        }
        _ => false,
    };
    // The exact named-spell fallback places the source before its life gain.
    // The existing departure receipt still owns retirement of that stack object.
    if !named_fallback && !current.body.get(current.path.root()..).is_some_and(has_terminal_source_move) {
        return Ok(None);
    }
    let receipt = host.events_departure(state, source)
        .ok_or_else(|| invalid_state("terminal spell movement lost its departure"))?;
    let event = host.events_event_at(state, receipt.event)
        .ok_or_else(|| invalid_state("terminal spell movement lost its event"))?;
    let cause_matches = if matches!(current.body.get(current.path.root()), Some(Operation::EncodeCipher)) {
        host.cipher_valid_encode_departure(state, catalog, entry, receipt)
    } else {
        event.cause == cause(entry)
    };
    if receipt.before.object != source || receipt.before.origin != Zone::Stack
        || receipt.before.definition != entry.object.program.card || !cause_matches
        || !matches!(event.kind, EventKind::ZoneChanged {
            from: Some(previous), origin: Zone::Stack, destination, ..
        } if previous == source && destination == receipt.destination)
    {
        return Err(invalid_state("terminal spell movement differs from its resolving source"));
    }
    Ok(Some(ZoneArrival {
        previous: source, object: receipt.arrival, destination: receipt.destination,
        event: receipt.event, departure: receipt.before.clone(),
    }))
}

pub fn source_sacrifice_search_payload(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
    else { return Ok(false) };
    let [source_effect] = ability.instructions.as_slice() else { return Ok(false) };
    let Some(Operation::ReflexiveTrigger { body, .. }) = source_effect.source_sacrifice_search()
    else {
        return Ok(false);
    };
    if resolution_ability(host, catalog, entry)? != Some(ability)
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.reflexive_body != body
        || entry.reflexive_paid_x.is_some() || !entry.trigger_context.is_none()
        || !entry.object.targets.is_empty() || !entry.triggered_target_groups.is_empty()
        || !entry.trigger_occurrence.is_some_and(|receipt|
            entry.object.source.is_some_and(|source| host.events_occurrences_is_source_sacrifice_event(
                state, receipt.cause, source, entry.object.controller,
            )))
    {
        return Err(invalid_state("land-search reflexive resolution lost its exact source sacrifice"));
    }
    Ok(true)
}

