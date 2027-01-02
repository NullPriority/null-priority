//! Battlefield activation submodule: `modifiers`.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

#[allow(unused_imports)]
use crate::game::artifacts::CardDefinitionExt as _;
#[allow(unused_imports)]
use std::collections::BTreeSet;

#[allow(unused_imports)]
use crate::actions::funding::{FundingGroup, FundingStep};
#[allow(unused_imports)]
use crate::actions::payment::{PaymentPlan, PaymentWindow, Price};
#[allow(unused_imports)]
use crate::actions::resources::{SpendContext, SpendScope};
#[allow(unused_imports)]
use crate::actions::{
    ActionOutcome, PaidCostReceipt, PriorityContext, TargetContext, choice_values, definition,
    live_player, reject,
};
#[allow(unused_imports)]
use crate::host::ActionsCastingHost;
#[allow(unused_imports)]
use crate::game::artifacts::action_targets::AffectedSpellController;
#[allow(unused_imports)]
use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
#[allow(unused_imports)]
use crate::game::artifacts::activation_requirements::{
    ActivationManaAdjustment, ActivationManaScaling, ActivationPriceOption, ActivationRequirements,
    ActivationUseLimit, AttachmentActivation, ManaAdjustmentDirection, PaidActivationPrice,
};
#[allow(unused_imports)]
use crate::game::artifacts::cost::{CostSlotId, PaidObjectCost};
#[allow(unused_imports)]
use crate::game::artifacts::entry::BasicLandType;
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAbilityScope, ActivationAccess,
    ActivationCostModifier, ActivationResult, ActivationSubjectRelation,
    ActivationTargetCondition, ActivationTargetRelation, ActivationTiming, CardType, Catalog,
    CounterKind, Keyword, ManaBundle, ManaColor, ManaCost, ManaOutput,
};
#[allow(unused_imports)]
use crate::game::effects::static_permissions::{StaticManaSpendingMode, StaticPermissionSource};
#[allow(unused_imports)]
use crate::game::events::{
    CounterDirection, DepartureCause, DepartureDemand, EventKind, PaidCounterRemoval,
    PaidDepartureKind, ResolvedCounterLeg, ZoneProposal, counter_name,
};
#[allow(unused_imports)]
use crate::game::layers::{CharacteristicRead, MatchContext, ReadStage};
#[allow(unused_imports)]
use crate::game::scheduler::{ProgramRef, StackKind, StackObject, Step, turn};
#[allow(unused_imports)]
use crate::game::state::{
    AttachmentTarget, Card, ManaSourceLot, ObjectRef, Player, PlayerCounterName,
    ReversibleManaStamp, SeatId, SpentManaPortion, State, Zone,
};
#[allow(unused_imports)]
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection,
};
#[allow(unused_imports)]
use super::*;

pub(crate) fn has_price_options(spec: &ActivationSpec) -> bool {
    !spec.requirements.price_options.is_empty()
}

pub(crate) fn resolve_price_mana<'a>(
    spec: &'a ActivationSpec,
    price: &'a Option<ActivationPriceOption>,
) -> &'a crate::game::artifacts::ManaCost {
    price.as_ref().map_or(&spec.cost.mana, |option| &option.mana)
}

fn activation_mana_adjustment_factor(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    scaling: &ActivationManaScaling,
    targets: Option<&[ObjectRef]>,
) -> Result<u64, Error> {
    let context = MatchContext {
        controller: actor,
        source: Some(source),
    };
    match scaling {
        ActivationManaScaling::TargetCreaturePower | ActivationManaScaling::TargetCreaturePowerAtMost { .. } => {
            let Some([target]) = targets else { return Ok(0); };
            if !state.object(*target).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Err(reject("Target-power price lost its chosen battlefield creature"));
            }
            let power = CharacteristicRead::with_host(state, catalog, host).current(*target)?
                .filter(|facts| facts.has_type(CardType::Creature))
                .and_then(|facts| facts.power)
                .ok_or_else(|| reject("Target-power price requires the selected creature's current power"))?;
            Ok(match scaling {
                ActivationManaScaling::TargetCreaturePower => u64::try_from(power.max(0)).unwrap_or(0),
                ActivationManaScaling::TargetCreaturePowerAtMost { maximum } => u64::from(power <= *maximum),
                _ => return Err(reject("Invalid target-power price")),
            })
        }
        ActivationManaScaling::AnyOpponentNonbasicLandThreshold {minimum} => {
            let mut counts=std::collections::BTreeMap::<SeatId,usize>::new();
            let read=CharacteristicRead::new(state,catalog);
            for card in state.battlefield() {
                if card.phased_out {continue;}
                if let Some(facts)=read.current(card.reference())?
                    && facts.controller!=actor && !facts.basic && facts.has_type(CardType::Land)
                    && state.player(facts.controller)?.in_game
                {
                    let count=counts.entry(facts.controller).or_default();
                    *count+=1;
                    if *count>=usize::from(*minimum) {return Ok(1);}
                }
            }
            Ok(0)
        }
        ActivationManaScaling::PublicCondition { condition } => {
            Ok(u64::from(host.public_condition_holds(
                state, catalog, condition, context, None,
            )?))
        }
        ActivationManaScaling::QueryQuantity { quantity } => {
            let value =
                host.read_quantity_wide(state, catalog, quantity, context, ReadStage::Complete)?
                    .unwrap_or(0);
            Ok(u64::try_from(value.max(0)).unwrap_or(0))
        }
        ActivationManaScaling::SourceCounter { counter } => {
            let count = state
                .object(source)
                .ok()
                .and_then(|card| card.counters.get(counter_name(*counter)).copied())
                .unwrap_or(0);
            Ok(u64::from(count))
        }
        ActivationManaScaling::DistinctBasicLandTypes => {
            let count = host.count_controlled_distinct_basic_land_types(state, catalog, actor)?
                .unwrap_or(0);
            Ok(u64::try_from(count.max(0)).unwrap_or(0))
        }
        ActivationManaScaling::DistinctPublicNames => {
            let frame = CharacteristicRead::with_host(state, catalog, host);
            let mut names = BTreeSet::<String>::new();
            for candidate in state
                .battlefield()
                .filter(|card| !card.phased_out && card.controller == actor)
            {
                if let Some(facts) = frame.current(candidate.reference())?
                    && facts.types.contains(&CardType::Land)
                    && !facts.name.is_empty()
                {
                    names.insert(facts.name);
                }
            }
            Ok(names.len() as u64)
        }
        ActivationManaScaling::ControllerRadCounters => {
            let count = state.player_counter(actor, &PlayerCounterName::rad()).map_err(Error::from)?;
            Ok(u64::from(count))
        }
        ActivationManaScaling::ControllerModifiedCreatures => {
            use crate::game::artifacts::{ControllerRelation, ObjectPredicate, ObjectStatePredicate};
            // A completed characteristic record alone omits counters and attachments.
            let query = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    modified: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            };
            let objects = host.select_battlefield(state, catalog, &query, context)?;
            Ok(objects.len() as u64)
        }
        ActivationManaScaling::MaxCreaturePower => {
            let mut max_power = 0i32;
            for candidate in state
                .battlefield()
                .filter(|card| !card.phased_out && card.controller == actor)
            {
                if let Some(creature) = host.effective_creature(state, catalog, candidate.reference())? {
                    max_power = max_power.max(creature.power);
                }
            }
            Ok(u64::try_from(max_power).unwrap_or(0))
        }
    }
}

pub(crate) fn adjusted_activation_mana(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    base: ManaCost,
    adj: Option<&ActivationManaAdjustment>,
    targets: Option<&[ObjectRef]>,
) -> Result<ManaCost, Error> {
    let Some(adj) = adj else {
        return Ok(base);
    };
    let factor = activation_mana_adjustment_factor(host, state, catalog, actor, source, &adj.scaling, targets)?;
    if factor == 0 {
        return Ok(base);
    }
    let mut generic = u64::from(base.generic);
    let mut colored = base.colored.map(u64::from);
    let adj_generic = u64::from(adj.mana.generic).saturating_mul(factor);
    let adj_colored = adj
        .mana
        .colored
        .map(|amount| u64::from(amount).saturating_mul(factor));
    match adj.direction {
        ManaAdjustmentDirection::Reduce => {
            // CR 118.7a: reduce generic mana, clamping at 0.
            // CR 118.7b: reduce matching colored symbols first; excess colored
            // mana reduction reduces generic mana, clamping at 0.
            generic = generic.saturating_sub(adj_generic);
            for (index, (slot, reduction)) in colored.iter_mut().zip(adj_colored).enumerate() {
                let reduced = (*slot).min(reduction);
                *slot -= reduced;
                let excess = reduction - reduced;
                if excess > 0 && index < 5 {
                    generic = generic.saturating_sub(excess);
                }
            }
        }
        ManaAdjustmentDirection::Increase => {
            generic = generic.saturating_add(adj_generic);
            for (slot, increase) in colored.iter_mut().zip(adj_colored) {
                *slot = slot.saturating_add(increase);
            }
        }
    }
    let overflow = || {
        Error::new(
            ErrorCode::InvalidState,
            "Adjusted activation mana cost exceeds supported bounds",
        )
    };
    let mut out_colored = [0u16; 6];
    for (dst, src) in out_colored.iter_mut().zip(colored) {
        *dst = u16::try_from(src).map_err(|_| overflow())?;
    }
    Ok(ManaCost {
        generic: u16::try_from(generic).map_err(|_| overflow())?,
        colored: out_colored,
    })
}

fn activation_modifier_controller_matches(
    relation: AffectedSpellController,
    provider_controller: SeatId,
    subject_player: SeatId,
) -> bool {
    match relation {
        AffectedSpellController::SourceController => subject_player == provider_controller,
        AffectedSpellController::Opponents => subject_player != provider_controller,
        AffectedSpellController::AllPlayers => true,
    }
}

enum ActivationPriceAction<'a> {
    Activating(&'a ActivationSpec),
    UnlockingRoom,
}

fn activation_modifier_scope_matches(
    scope: ActivationAbilityScope,
    action: &ActivationPriceAction<'_>,
) -> bool {
    let ActivationPriceAction::Activating(spec) = action else {
        return scope == ActivationAbilityScope::RoomUnlock;
    };
    match scope {
        ActivationAbilityScope::All => true,
        ActivationAbilityScope::Equip => {
            spec.requirements.attachment == Some(AttachmentActivation::Equip)
        }
        ActivationAbilityScope::Nonmana => matches!(spec.result, ActivationResult::Stack),
        ActivationAbilityScope::Cycling => spec.access == ActivationAccess::CyclingHand,
        ActivationAbilityScope::Ninjutsu => np_card_program::vocabulary::ninjutsu::is_ninjutsu_activation(spec),
        ActivationAbilityScope::Boast => spec.requirements.boast,
        ActivationAbilityScope::Loyalty => spec.cost.loyalty_delta.is_some(),
        ActivationAbilityScope::RoomUnlock => false,
    }
}

fn activation_target_condition_matches(host: &dyn ActionsCastingHost,
    state: &State,
    _catalog: &Catalog,
    frame: &CharacteristicRead<'_>,
    provider: &Card,
    tc: &ActivationTargetCondition,
    declared_targets: Option<&[ObjectRef]>,
    is_increase: bool,
) -> Result<bool, Error> {
    let provider_ctx = MatchContext {
        controller: provider.controller,
        source: Some(provider.reference()),
    };
    let Some(targets) = declared_targets else {
        // Pre-target offer check: defer taxes until targets are declared; allow
        // reductions when a qualifying object exists on the battlefield.
        if is_increase {
            return Ok(false);
        }
        return match tc.relation {
            ActivationTargetRelation::Source => Ok(provider.zone == Zone::Battlefield),
            ActivationTargetRelation::Attached => Ok(provider.attached_to.is_some()),
            ActivationTargetRelation::Query => {
                for candidate in state.battlefield().filter(|card| !card.phased_out) {
                    if !activation_modifier_controller_matches(
                        tc.controller_relation,
                        provider.controller,
                        candidate.controller,
                    ) {
                        continue;
                    }
                    if let Some(facts) = frame.current(candidate.reference())?
                        && host.matches_predicate(&facts, &tc.predicate, provider_ctx)
                    {
                        return Ok(true);
                    }
                }
                Ok(false)
            }
        };
    };
    match tc.relation {
        ActivationTargetRelation::Source => Ok(targets.contains(&provider.reference())),
        ActivationTargetRelation::Attached => Ok(matches!(
            provider.attached_to,
            Some(AttachmentTarget::Object(attached)) if targets.contains(&attached)
        )),
        ActivationTargetRelation::Query => {
            for target in targets {
                let Ok(candidate) = state.object(*target) else {
                    continue;
                };
                if !activation_modifier_controller_matches(
                    tc.controller_relation,
                    provider.controller,
                    candidate.controller,
                ) {
                    continue;
                }
                if let Some(facts) = frame.current(*target)?
                    && host.matches_predicate(&facts, &tc.predicate, provider_ctx)
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
    }
}

pub fn apply_global_activation_cost_modifiers(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    spec: &ActivationSpec,
    base: ManaCost,
    declared_targets: Option<&[ObjectRef]>,
) -> Result<ManaCost, Error> {
    apply_global_price_modifiers(host, state,catalog,actor,source,ActivationPriceAction::Activating(spec),base,declared_targets)
}

pub fn apply_room_unlock_cost_modifiers(
    host: &dyn ActionsCastingHost, state:&State,catalog:&Catalog,actor:SeatId,source:ObjectRef,base:ManaCost,
) -> Result<ManaCost,Error> {
    apply_global_price_modifiers(host, state,catalog,actor,source,ActivationPriceAction::UnlockingRoom,base,Some(&[]))
}

fn apply_global_price_modifiers(host: &dyn ActionsCastingHost,
    state:&State,catalog:&Catalog,actor:SeatId,source:ObjectRef,action:ActivationPriceAction<'_>,
    base:ManaCost,declared_targets:Option<&[ObjectRef]>,
) -> Result<ManaCost,Error> {
    if catalog.schema_version() < 6 {
        return Ok(base);
    }
    let frame = CharacteristicRead::with_host(state, catalog, host);
    let mut source_facts_cache: Option<Option<crate::game::layers::CharacteristicFacts>> = None;
    let mut total_increase = 0u64;
    let mut floored_reductions: Vec<(u64, u64)> = Vec::new();
    let mut unfloored_reduction = 0u64;

    for provider in state
        .battlefield()
        .filter(|card| !card.phased_out && !card.face_down)
    {
        if state.synthetic_token_form(provider.reference()).is_some() {
            continue;
        }
        let Ok(provider_def) = definition(catalog, provider) else {
            continue;
        };
        let modifiers: Vec<&ActivationCostModifier> = provider_def
            .live_programs(provider)
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::ActivationCost { modifier }
                    if host.component_ability_active(
                        state,
                        catalog,
                        provider.reference(),
                        &ability.id,
                    ).unwrap_or(false) =>
                {
                    Some(modifier)
                }
                _ => None,
            })
            .collect();
        if modifiers.is_empty() {
            continue;
        }
        let provider_ctx = MatchContext {
            controller: provider.controller,
            source: Some(provider.reference()),
        };
        for modifier in modifiers {
            if !activation_modifier_scope_matches(modifier.ability_scope, &action) {
                continue;
            }
            if !activation_modifier_controller_matches(
                modifier.affected_controller,
                provider.controller,
                actor,
            ) {
                continue;
            }
            if modifier.source_is_provider && source != provider.reference() {
                continue;
            }
            let subject_ok = match modifier.subject_relation {
                ActivationSubjectRelation::Any => true,
                ActivationSubjectRelation::EnchantedObject => {
                    provider.attached_to == Some(AttachmentTarget::Object(source))
                }
                ActivationSubjectRelation::OtherEquipment => {
                    if source == provider.reference() {
                        false
                    } else {
                        let facts = match &source_facts_cache {
                            Some(cached) => cached.as_ref(),
                            None => {
                                source_facts_cache = Some(frame.current(source)?);
                                source_facts_cache.as_ref().and_then(Option::as_ref)
                            }
                        };
                        facts.is_some_and(|f| {
                            host.matches_predicate(f, &modifier.predicate, provider_ctx)
                        })
                    }
                }
                ActivationSubjectRelation::Query => {
                    let facts = match &source_facts_cache {
                        Some(cached) => cached.as_ref(),
                        None => {
                            source_facts_cache = Some(frame.current(source)?);
                            source_facts_cache.as_ref().and_then(Option::as_ref)
                        }
                    };
                    facts.is_some_and(|f| {
                        host.matches_predicate(f, &modifier.predicate, provider_ctx)
                    })
                }
            };
            if !subject_ok {
                continue;
            }
            if let Some(tc) = &modifier.target_condition
                && !activation_target_condition_matches(host,
                    state,
                    catalog,
                    &frame,
                    provider,
                    tc,
                    declared_targets,
                    modifier.generic_increase > 0,
                )?
            {
                continue;
            }
            let factor = if let Some(predicate) = &modifier.scale_by_controlled_count {
                host.select_battlefield(state, catalog, predicate, provider_ctx)?.len() as u64
            } else if modifier.scale_by_source_power {
                host.effective_creature(state, catalog, provider.reference())?
                    .map_or(0u64, |c| u64::try_from(c.power.max(0)).unwrap_or(0))
            } else {
                1u64
            };
            if factor == 0 {
                continue;
            }
            if modifier.generic_increase > 0 {
                total_increase = total_increase
                    .saturating_add(u64::from(modifier.generic_increase).saturating_mul(factor));
            } else if modifier.generic_reduction > 0 {
                let amount = u64::from(modifier.generic_reduction).saturating_mul(factor);
                if modifier.minimum_mana > 0 {
                    floored_reductions.push((amount, u64::from(modifier.minimum_mana)));
                } else {
                    unfloored_reduction = unfloored_reduction.saturating_add(amount);
                }
            }
        }
    }

    if total_increase == 0 && floored_reductions.is_empty() && unfloored_reduction == 0 {
        return Ok(base);
    }
    let colored_sum: u64 = base.colored.iter().map(|&c| u64::from(c)).sum();
    let mut generic = u64::from(base.generic).saturating_add(total_increase);
    // CR 601.2f: apply increases first, then floored reductions, then unfloored
    // reductions; colored pips are never reduced by generic adjustments.
    for (reduction, floor) in floored_reductions {
        let total = generic.saturating_add(colored_sum);
        let cap = total.saturating_sub(floor);
        generic = generic.saturating_sub(reduction.min(cap));
    }
    generic = generic.saturating_sub(unfloored_reduction);
    let generic = u16::try_from(generic).map_err(|_| {
        Error::new(
            ErrorCode::InvalidState,
            "Adjusted activation mana cost exceeds supported bounds",
        )
    })?;
    Ok(ManaCost {
        generic,
        colored: base.colored,
    })
}

