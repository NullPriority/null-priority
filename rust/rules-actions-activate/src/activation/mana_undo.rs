//! Battlefield activation submodule: `mana_undo`.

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

pub(crate) fn activate_mana(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    output: &ManaOutput,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Activation source is stale"))?;
    if ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0) {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Mana abilities with X costs are not supported",
        ));
    }
    if spec.access == ActivationAccess::HandOwner && spec.cost.exile_source {
        use crate::game::events;
        let ManaOutput::FixedBundle(bundle) = output else {
            return Err(reject("hand exile requires a fixed output"));
        };
        if catalog.schema_version() < 6 || !other_zone_available(player, card, spec.access)
            || !spec.requirements.is_empty() || !selection.choices.is_empty()
            || !ability.targets.is_empty() || !ability.target_groups.is_empty()
            || !ability.instructions.is_empty() || !ability.modes.is_empty()
            || !matches!(&ability.kind, AbilityKind::Activated { activation } if activation == spec)
            || !matches!(&spec.result, ActivationResult::Mana(actual) if actual == output)
            || spec.validate_for_version(ability.costs.as_ref(), catalog.schema_version()).is_err()
            || !pool_accepts(player, *bundle)
        {
            return Err(reject("invalid hand exile mana payment"));
        }
        let snow = definition(catalog, card)?.snow;
        let payment = commit_source_departure(host,
            state, catalog, actor, source, ability, spec, &DepartureDemand::default(),
        )?.ok_or_else(|| reject("hand exile mana lacks a paid departure"))?;
        let paid = host.paid_departure(
            state, source, payment.departure_event, actor, &ability.id,
            CostSlotId::SOURCE, PaidDepartureKind::Exile,
        )?;
        if paid.before.origin != Zone::Hand || paid.before.owner != actor
            || paid.destination != Zone::Exile || state.object(paid.arrival)?.zone != Zone::Exile
        {
            return Err(reject("hand exile mana did not exile the paid incarnation"));
        }
        // The private card becomes public through its paid exile. Preserve its
        // pre-payment identity in both the mana lot and the caused event.
        let first = state.mana_source_lots(actor)?.len();
        host.clear_mana_reversibility(state, actor)?;
        host.add_mana(state, actor, *bundle)?;
        host.record_mana_lot(state, actor, ManaSourceLot {
            source, bundle:*bundle, restriction:None, reversible:None, snow,
            production_event:None, retain_until:None,
        })?;
        let event = host.emit_caused(state, payment.departure_event, EventKind::ManaProduced {
            seat:actor, source, ability:ability.id.clone(), bundle:*bundle,
            input_spent:None, restriction:None, snow, treasure:false,
        })?;
        host.bind_mana_production_events(state, actor, first, &[event])?;
        return Ok(ActionOutcome {
            stack:None, provisional_cast:None, events:Vec::new(), paid_cost:None,
            pending_land:None, note:None, wards:Vec::new(),
        });
    }
    let has_exhaust_once = has_exhaust_once_limit(spec);
    if has_exhaust_once
        && !exhaust_activation_permitted(state, catalog.schema_version(), source, &ability.id, spec)
    {
        return Err(reject(if catalog.schema_version() < 6 {
            "Exhaust activation limit requires schema version 6"
        } else {
            "Exhaust activation limit already used for this permanent"
        }));
    }
    let paid_sacrifice_mana =
        matches!(output, ManaOutput::Scalar { amount: np_card_program::artifacts::activation::ScalarManaAmount::PaidSacrificeManaValue, .. });
    let preselected_mode = if let Some((colors, count, exact)) = mana_allocation(host, state, catalog, actor, source, spec)? {
        let (bundle, remaining) = storage_split(colors, count, selection, true)?;
        if exact && remaining != 0 {
            return Err(reject("Mana allocation must use the entire live amount"));
        }
        Some((ManaModeId::Bundle(bundle), bundle))
    } else if paid_sacrifice_mana {
        None
    } else {
        let modes = available_mana_modes(host, state, catalog, player, source, output)?;
        Some(read_mana_mode(player, &modes, selection)?)
    };
    let declaration = if ability.costs.is_some() {
        let frame = CharacteristicRead::with_host(state, catalog, host);
        Some(host.declare_object_payment(
            &frame,
            actor,
            source,
            ability.costs.as_ref(),
            selection,
            crate::actions::declaration::Terms::default(),
        )?)
    } else {
        None
    };
    if paid_sacrifice_mana {
        let [chosen] = declaration
            .as_ref()
            .map(|decl| decl.objects.as_slice())
            .unwrap_or(&[])
        else {
            return Err(reject(
                "Paid sacrifice mana requires exactly one sacrificed object",
            ));
        };
        let preview = host.scalar_mana_preview_modes(
            state,
            catalog,
            actor,
            chosen.object,
            output,
        )?;
        let _ = read_mana_mode(player, &preview, selection)?;
    }
    let price = selected_price(host, state, catalog, spec, player, selection)?;
    let paid_input = if let Some(option) = price {
        let funding = host.discover_funding(state, catalog, player)?;
        let plan = window_for_price(host,
            state,
            player,
            catalog,
            card,
            spec,
            &option.mana,
            option.snow,
            0,
            None,
            &funding,
        )?
        .plan(selection)?;
        let spent = commit_payment(host, state, catalog, actor, plan)?;
        spent.into_iter().any(|amount| amount > 0).then_some(spent)
    } else if spec.cost.costs_mana()
        || matches!(
            spec.requirements
                .local_mana_adjustment
                .as_ref()
                .map(|adj| adj.direction),
            Some(ManaAdjustmentDirection::Increase)
        )
    {
        let funding = host.discover_funding(state, catalog, player)?;
        let plan = window(host, state, player, catalog, card, spec, &funding)?.plan(selection)?;
        Some(commit_payment(host, state, catalog, actor, plan)?)
    } else {
        None
    };
    if let Some(option) = price {
        if option.life > 0 {
            host.pay_activation_life(state, catalog, actor, source, &ability.id, option.life)?;
        }
    }
    if spec.cost.life_payment > 0 {
        host.pay_activation_life(state, catalog, actor, source, &ability.id, spec.cost.life_payment)?;
    }
    if spec.cost.energy_payment > 0 {
        pay_activation_energy(host, state, catalog, actor, spec.cost.energy_payment)?;
    }
    if !matches!(spec.requirements.mana_aftermath,
        Some(crate::game::artifacts::activation_requirements::ManaAftermath::SacrificeWhenCounterEmpty(_)))
    {
        host.pay_source_counter(
            state,
            actor,
            source,
            &ability.id,
            spec.requirements.source_counter,
        )?;
    }
    let paid_objects = if let Some(declaration) = declaration.as_ref() {
        let source_demand = if catalog.schema_version() >= 5 && !spec.cost.tap_source {
            DepartureDemand {
                effective: true,
                ..DepartureDemand::default()
            }
        } else {
            DepartureDemand::default()
        };
        host.commit_object_payment(
            state,
            catalog,
            actor,
            source,
            ability,
            declaration,
            source_demand,
        )?
    } else {
        Vec::new()
    };
    let (mode, bundle) = match preselected_mode {
        Some(pair) => pair,
        None => {
            let modes = host.scalar_mana_modes_with_paid(
                state,
                catalog,
                actor,
                source,
                &ability.id,
                output,
                &paid_objects,
            )?;
            let post_player = live_player(state, actor)?;
            read_mana_mode(post_player, &modes, selection)?
        }
    };
    if spec.requirements.mana_self_damage.is_some()
        && (catalog.schema_version() < 6
            || spec.cost.sacrifice_source
            || spec.cost.exile_source)
    {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Mana self-damage requires schema version 6 and cannot accompany source sacrifice or exile",
        ));
    }
    if spec.requirements.skip_actor_untap
        && (catalog.schema_version() < 6
            || spec.cost.sacrifice_source
            || spec.cost.exile_source)
    {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Skip-actor-untap mana requires schema version 6 and cannot accompany source sacrifice or exile",
        ));
    }
    let event = produce(host,
        state,
        catalog,
        actor,
        FundingStep {
            source,
            ability: ability.id.clone(),
            mode,
            input: None,
            restriction: spec.spend_restriction.clone(),
            bundle,
            quoted_lots: None,
            self_damage: spec.requirements.mana_self_damage.unwrap_or(0),
        },
        paid_input,
        Some(spec.cost.tap_source),
        &paid_objects,
        true,
    )?;
    let source_departed = paid_objects
        .iter()
        .any(|paid| paid.object == source && !paid.tap_paid);
    if !source_departed && !matches!(spec.live_allocation(), Some((
        crate::game::artifacts::activation::ScalarManaAmount::SourcePowerCombination, _
    ))) {
        record_activation_usage(host, state, catalog.schema_version(), source, &ability.id, spec, false)?;
    }
    Ok(match event {
        Some(event) => ActionOutcome::complete(event),
        None => ActionOutcome {
            stack: None,
            provisional_cast: None,
            events: Vec::new(),
            paid_cost: None,
            pending_land: None,
            note: None,
            wards: Vec::new(),
        },
    })
}


fn basic_fixed_mana(
    catalog: &Catalog,
    card: &Card,
    ability: &str,
    bundle: ManaBundle,
) -> Result<bool, Error> {
    let printed = definition(catalog, card)?;
    if !printed.basic
        || !printed.has_type(CardType::Land)
        || card.zone != Zone::Battlefield
        || card.face_down
        || card.phased_out
        || card.attached_to.is_some()
        || !card.attachments.is_empty()
        || bundle.into_iter().map(u64::from).sum::<u64>() != 1
    {
        return Ok(false);
    }
    let [candidate] = printed.live_face_abilities(card) else {
        return Ok(false);
    };
    Ok(candidate.id == ability
        && candidate.costs.is_none()
        && matches!(
            &candidate.kind,
            AbilityKind::Activated { activation }
                if activation.timing == ActivationTiming::Priority
                    && activation.cost.tap_source
                    && !activation.cost.sacrifice_source
                    && !activation.cost.discard_source
                    && !activation.cost.costs_mana()
                    && !activation.cost.has_non_mana_payment()
                    && activation.requirements.is_empty()
                    && activation.spend_restriction.is_none()
                    && matches!(&activation.result, ActivationResult::Mana(ManaOutput::FixedBundle(produced))
                        if *produced == bundle)
        ))
}

pub fn can_ignore_ordinary_mana(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    offer: &Offer,
) -> Result<bool, Error> {
    let Action::Activate { source, ability } = &offer.action else {
        return Ok(false);
    };
    if !offer.choices.is_empty() {
        return Ok(false);
    }
    let Ok(card) = state.object(*source) else {
        return Ok(false);
    };
    if card.tapped || card.controller != actor {
        return Ok(false);
    }
    let definition = definition(catalog, card)?;
    let Some(spec) = definition.live_programs(card).iter().find_map(|entry| {
        if entry.id != *ability {
            return None;
        }
        match &entry.kind {
            AbilityKind::Activated { activation } => Some(activation),
            _ => None,
        }
    }) else {
        return Ok(false);
    };
    let ActivationResult::Mana(ManaOutput::FixedBundle(bundle)) = &spec.result else {
        return Ok(false);
    };
    if !basic_fixed_mana(catalog, card, ability, *bundle)? {
        return Ok(false);
    }
    if catalog.schema_version() < 4 {
        // Earlier native formats do not publish ordinary paid-tap observers.
        return Ok(true);
    }
    let proposal = crate::game::events::ManaProductionProposal {
        actor,
        source: *source,
        ability: ability.clone(),
        paid_tap: true,
        replaced_bundle: *bundle,
        input_spent: None,
        restriction: None,
    };
    Ok(
        host.can_ignore_mana_production(state, catalog, &proposal)?,
    )
}

pub fn undo_source(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Option<ObjectRef>, Error> {
    Ok(latest_reversible(host, state, catalog, actor)?.map(|(lot, _)| lot.source))
}

fn latest_reversible<'a>(host: &dyn ActionsCastingHost,
    state: &'a State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Option<(&'a ManaSourceLot, &'a ReversibleManaStamp)>, Error> {
    let Some(lot) = state.mana_source_lots(actor).map_err(Error::from)?.last() else {
        return Ok(None);
    };
    let Some(stamp) = &lot.reversible else {
        return Ok(None);
    };
    let clock = host.priority_window_clock(state);
    let Ok(card) = state.object(lot.source) else {
        return Ok(None);
    };
    let pool = live_player(state, actor)?.mana;
    if stamp.turn_sequence != clock.turn
        || stamp.step != turn(state).step
        || stamp.priority_epoch != clock.priority_epoch
        || card.controller != actor
        || !card.tapped
        || card.last_activation_turn != Some(stamp.turn_sequence)
        || (0..6).any(|color| {
            pool[color].checked_sub(lot.bundle[color]) != Some(stamp.before_pool[color])
        })
        || !basic_fixed_mana(catalog, card, &stamp.ability, lot.bundle)?
    {
        return Ok(None);
    }
    Ok(Some((lot, stamp)))
}

pub fn undo(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
) -> Result<ActionOutcome, Error> {
    let Some((lot, stamp)) = latest_reversible(host, state, catalog, actor)? else {
        return Err(reject("There is no valid latest reversible mana source"));
    };
    if lot.source != source {
        return Err(reject(
            "Only the latest reversible mana source can be undone",
        ));
    }
    let snow = lot.snow;
    let stamp = stamp.clone();
    let bundle = host
        .undo_reversible_mana(state, actor, source, &stamp)
        .map_err(Error::from)?;
    Ok(ActionOutcome::complete(EventKind::ManaUndone {
        seat: actor,
        source,
        ability: stamp.ability,
        bundle,
        snow,
    }))
}

fn produce(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    selected: FundingStep,
    paid_input: Option<ManaBundle>,
    explicit_paid_tap: Option<bool>,
    paid_objects: &[PaidObjectCost],
    direct: bool,
) -> Result<Option<EventKind>, Error> {
    let input_spent = if let Some(color) = selected.input {
        debug_assert!(paid_input.is_none());
        let mut pool = live_player(state, actor)?.mana;
        let mut spent = [0; 6];
        spent[color.index()] = 1;
        let spending_modes = active_mana_spending_modes(host, state, catalog, actor)?;
        let actual_spent = resolve_static_mana_spend(pool, spent, &spending_modes, false);
        for c in 0..6 {
            pool[c] = pool[c].checked_sub(actual_spent[c]).ok_or_else(|| {
                reject("The planned mana input is absent before this source activates")
            })?;
        }
        if catalog.schema_version() >= 4 {
            host
                .spend_mana(state, actor, actual_spent, [0; 6])
                .map_err(Error::from)?;
        } else {
            host.set_mana(state, actor, pool).map_err(Error::from)?;
        }
        Some(actual_spent)
    } else {
        paid_input
    };
    let reversible = if direct && input_spent.is_none() && catalog.schema_version() >= 3 {
        match state.object(selected.source) {
            Ok(card) => {
                if basic_fixed_mana(catalog, card, &selected.ability, selected.bundle)? {
                    let clock = host.priority_window_clock(state);
                    Some(ReversibleManaStamp {
                        ability: selected.ability.clone(),
                        turn_sequence: clock.turn,
                        step: turn(state).step,
                        priority_epoch: clock.priority_epoch,
                        before_pool: live_player(state, actor)?.mana,
                        previous_activation_turn: card.last_activation_turn,
                    })
                } else {
                    None
                }
            }
            Err(crate::game::state::StateError::StaleObject(_))
                if paid_objects
                    .iter()
                    .any(|paid| paid.object == selected.source && !paid.tap_paid) =>
            {
                None
            }
            Err(error) => return Err(Error::from(error)),
        }
    } else {
        None
    };
    if reversible.is_none() {
        host.clear_mana_reversibility(state, actor).map_err(Error::from)?;
    }
    if catalog.schema_version() >= 4 {
        let _events = host.commit_prepared_mana_step(state, catalog, actor, &selected, input_spent, explicit_paid_tap, paid_objects, reversible)?;
        return Ok(None);
    }
    let produced_bundle =
        multiply_tap_mana_bundle(host, state, catalog, actor, selected.source, selected.bundle)?;
    host
        .set_tapped(state, selected.source, true)
        .map_err(Error::from)?;
    host
        .add_mana(state, actor, produced_bundle)
        .map_err(Error::from)?;
    if catalog.schema_version() >= 3 {
        host
            .mark_permanent_activation(state, selected.source)
            .map_err(Error::from)?;
        if produced_bundle != [0; 6] {
            host
                .record_mana_lot(state, 
                    actor,
                    ManaSourceLot {
                        source: selected.source,
                        bundle: produced_bundle,
                        reversible,
                        restriction: selected.restriction,
                        retain_until: None,
                        snow: false,
                        production_event: None,
                    },
                )
                .map_err(Error::from)?;
        }
    }
    if catalog.schema_version() == 1 {
        let color = crate::game::artifacts::ManaColor::ALL
            .into_iter()
            .find(|&color| produced_bundle[color.index()] == 1)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Historical mana output lost its fixed color",
                )
            })?;
        return Ok(Some(EventKind::ManaAdded {
            seat: actor,
            source: selected.source,
            ability: selected.ability,
            color,
            amount: 1,
        }));
    }
    Ok(Some(EventKind::ManaProduced {
        seat: actor,
        source: selected.source,
        ability: selected.ability,
        bundle: produced_bundle,
        input_spent,
        restriction: None,
        snow: false,
        treasure: false,
    }))
}

pub fn commit_payment(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    plan: PaymentPlan,
) -> Result<ManaBundle, Error> {
    Ok(commit_payment_with_receipt(host, state, catalog, actor, plan)?.amounts)
}

pub struct CommittedManaPayment {
    pub amounts: ManaBundle,
    pub sources: Vec<SpentManaPortion>,
}

pub fn commit_payment_with_receipt(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    plan: PaymentPlan,
) -> Result<CommittedManaPayment, Error> {
    for step in plan.steps {
        if let Some(event) = produce(host, state, catalog, actor, step, None, None, &[], false)? {
            host.publish_action_event(state, catalog, event).map_err(Error::from)?;
        }
    }
    let pool = live_player(state, actor)?.mana;
    let spending_modes = active_mana_spending_modes(host, state, catalog, actor)?;
    let for_creature = plan.scope.context().allows_creature_only();
    let actual_spent =
        resolve_static_mana_spend(pool, plan.spent, &spending_modes, for_creature);
    let actual_remaining = if actual_spent == plan.spent {
        if !(0..6)
            .all(|color| pool[color].checked_sub(plan.spent[color]) == Some(plan.remaining[color]))
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Quoted balance differs from committed funding",
            ));
        }
        plan.remaining
    } else {
        let mut next = pool;
        for color in 0..6 {
            next[color] = next[color].checked_sub(actual_spent[color]).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Quoted balance differs from committed funding",
                )
            })?;
        }
        next
    };
    let collect = state.rules_profile().edition()
        == crate::game::rules_profile::RulesEdition::StateAuthority;
    let sources = if collect || catalog.schema_version() >= 4 {
        host.debit_mana(state, 
            actor,
            actual_spent,
            plan.restricted_spent,
            plan.snow_unrestricted,
            plan.snow_creature_only,
            collect,
            &|rule| host.spend_scope_permits(plan.scope, rule),
        )?
    } else {
        host.set_mana(state, actor, actual_remaining).map_err(Error::from)?;
        Vec::new()
    };
    Ok(CommittedManaPayment {
        amounts: actual_spent,
        sources,
    })
}

