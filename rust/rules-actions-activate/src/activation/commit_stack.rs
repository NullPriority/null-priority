//! Battlefield activation submodule: `commit_stack`.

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

struct CommittedStackSourceCosts {
    payer_cost: Option<crate::game::artifacts::activation_requirements::PayerCostReceipt>,
    waterbend: Option<crate::game::artifacts::cost::WaterbendPayment>,
    spent: ManaBundle,
    payment_sources: Vec<SpentManaPortion>,
    spent_sources: Vec<SpentManaPortion>,
    activation_price: Option<PaidActivationPrice>,
    counter: Option<crate::game::artifacts::activation_requirements::PaidCounterCost>,
}

fn lookup_activation(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability_id: &str,
    context: PriorityContext,
) -> Result<(crate::game::artifacts::CardId, AbilityDefinition, ActivationSpec), Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Activation source is stale"))?;
    let def = definition(catalog, card)?;
    let printed = (!card.face_down && state.synthetic_token_form(card.reference()).is_none())
        .then(|| def.live_programs(card).iter().find(|ability| ability.id == ability_id))
        .flatten();
    let ability = match printed {
        Some(printed) => printed.clone(),
        None => {
            let frame = CharacteristicRead::with_host(state, catalog, host);
            let grant = host.temporary_activation_active_frame(&frame, source)?
                .into_iter().find(|candidate| candidate.id == ability_id);
            match grant {
                Some(granted) => granted.clone(),
                None => synthesized_intrinsic_mana_ability(host, &frame, card, ability_id)?
                    .ok_or_else(|| reject("The activation no longer belongs to the source"))?,
            }
        }
    };
    let AbilityKind::Activated { activation: spec } = &ability.kind else {
        return Err(reject("The selected ability cannot be activated"));
    };
    let spec = spec.clone();
    if !available(host, state, catalog, player, card, &spec, &ability.id, Some(context))? {
        return Err(reject("The selected ability is no longer usable"));
    }
    Ok((def.id.clone(), ability, spec))
}


fn declare_stack_targets_and_costs(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<(Vec<crate::game::wire::Target>, Vec<crate::game::artifacts::cost::ModeId>, crate::game::artifacts::cost::CostDeclaration), Error> {
    let target_context = TargetContext::announcing(actor, source);
    let frame = CharacteristicRead::with_host(state, catalog, host);
    let (modes, targets, group) = host.declare_ability_targets(
        state,
        catalog,
        &frame,
        target_context,
        ability,
        &[],
        false,
        selection,
    )?;
    let terms = host.declaration_terms_read(ability.costs.as_ref(), selection, true)?;
    let mut declaration = host.declare_object_payment(
        &frame,
        actor,
        source,
        ability.costs.as_ref(),
        selection,
        terms,
    )?;
    if let Some(group) = group {
        declaration.target_groups = group.groups;
        declaration.damage_shares = group.shares;
    }
    host.record_modes(&mut declaration, ability, modes.clone());
    Ok((targets, modes, declaration))
}

fn pay_payer_cost(host: &dyn ActionsCastingHost,
    state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition,
    spec: &ActivationSpec, locked_life: i32,
) -> Result<Option<crate::game::artifacts::activation_requirements::PayerCostReceipt>, Error> {
    use crate::game::artifacts::activation_requirements::{ActivationSourcePayment as Price, PayerCostReceipt as Paid};
    use crate::game::events;
    let receipt = match spec.requirements.source_payment {
        None if spec.requirements.pay_mana_of_source_chosen_color => {
            let color = state.chosen_color(source).ok_or_else(||
                reject("Activation lost its exact chosen color"))?;
            Paid::SourceChosenColorMana { color }
        }
        Some(Price::CommanderIdentityLife) => {
            let amount = host.commander_identity_life_due(state, catalog, actor)?;
            let paid = if amount == 0 { None } else {
                Some(host.pay_activation_life(state, catalog, actor, source, &ability.id, amount)?)
            };
            Paid::CommanderIdentityLife { amount, paid }
        }
        Some(Price::HalfLifeUp) => {
            let amount = Price::half_life_up(locked_life);
            let paid = if amount == 0 { None } else {
                Some(host.pay_activation_life(state, catalog, actor, source, &ability.id, amount)?)
            };
            Paid::HalfLifeUp { basis: locked_life, paid }
        }
        Some(Price::DiscardHand) => {
            let hand = state.objects_in(actor, Zone::Hand);
            let count = u16::try_from(hand.len()).map_err(|_| reject("Hand exceeds paid occurrence bound"))?;
            let mut moves = Vec::with_capacity(hand.len());
            for (index, &id) in hand.iter().enumerate() {
                let card = state.card(id).ok_or_else(|| reject("Missing discard source"))?;
                if card.owner != actor || card.zone != Zone::Hand { return Err(reject("Stale discard source")); }
                let movement = ZoneProposal::for_object(state, card.reference(), Zone::Graveyard, None)?
                    .with_discard_actor(actor)?;
                moves.push((movement, DepartureCause::SelectedPaidCost {
                    payer: actor, ability: ability.id.clone(), cost_slot: CostSlotId::DISCARD_HAND,
                    occurrence: index as u16, operation: PaidDepartureKind::Discard,
                }, DepartureDemand::default()));
            }
            let batch = if moves.is_empty() { None } else {
                let arrivals = host.move_zones_for_cost(state,catalog,moves)?;
                if arrivals.len() != usize::from(count) { return Err(reject("Incomplete hand payment")); }
                host.publish_effect_discard(state,catalog,actor,actor,&arrivals,None)?
            };
            Paid::DiscardHand { count, batch }
        }
        Some(Price::MillOne) => {
            let top = state.top_of_library(actor).ok_or_else(|| reject("Mill payment requires one card"))?;
            let movement = ZoneProposal::for_object(state,top,Zone::Graveyard,None)?;
            let events::ZoneProgress::Complete(draft) = host.prepare_zone_with_options(
                state,catalog,vec![movement],events::ZoneOptions { milled:true, ..Default::default() },
            )? else { return Err(reject("Mill payment requires an unresolved replacement choice")); };
            let arrivals = host.commit_zone_change(state,catalog,draft)?;
            let [arrival] = arrivals.as_slice() else { return Err(reject("Missing mill payment")); };
            if arrival.previous != top { return Err(reject("Mill payment changed its subject")); }
            let action = host.publish_library_result(state,catalog,events::CommittedLibraryAction {
                actor, library_owner:actor, cause:Some(arrival.event),
                kind:events::LibraryActionKind::Mill { requested:1, milled:u32::from(arrival.destination == Zone::Graveyard) },
            })?;
            Paid::MillOne { action }
        }
        _ => return Ok(None),
    };
    Ok(Some(receipt))
}

fn commit_stack_source_costs(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    announced_x: Option<u32>,
    declared_targets: &[crate::game::wire::Target],
    selection: &Selection,
) -> Result<CommittedStackSourceCosts, Error> {
    if spec.cost.untap_source && host.attached_untap_prohibited(state, catalog, source)? {
        return Err(reject("Activation source cannot become untapped"));
    }
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Activation source is stale"))?;
    let extra_boast = host.extra_boast_permitted(
        state, catalog, actor, card, &ability.id, &spec.requirements,
    )?;
    let funding = host.discover_funding(state, catalog, player)?;
    let price = selected_price(host, state, catalog, spec, player, selection)?;
    let mana = resolve_price_mana(spec, &price);
    let snow = price.map_or(0, |option| option.snow);
    let loyalty_x = if ability.costs.as_ref().is_some_and(|cost| cost.loyalty_x) {
        let x = announced_x.ok_or_else(|| reject("Missing loyalty announcement"))?;
        if spec.cost.loyalty_delta != Some(0) || x > state.counter_kind_count(source, CounterKind::Loyalty)? {
            return Err(reject("Invalid loyalty X payment"));
        }
        Some(x)
    } else { None };
    let extra_generic = match (ability.costs.as_ref().map_or(0, |c| c.x_units), announced_x) {
        (x_units, Some(x)) if x_units > 0 => i64::from(x).saturating_mul(i64::from(x_units)),
        _ => 0,
    };
    let target_objects: Vec<ObjectRef> = declared_targets
        .iter()
        .filter_map(|target| match target {
            crate::game::wire::Target::Object { object } => Some(*object),
            _ => None,
        })
        .collect();
    let window = window_for_price(host,
        state,
        player,
        catalog,
        card,
        spec,
        mana,
        snow,
        extra_generic,
        Some(&target_objects),
        &funding,
    )?;
    let taps = selected_waterbend(host, state, catalog, actor, source, spec, selection)?;
    let locked_life = player.life;
    let mut waterbend = None;
    let plan = if spec.requirements.waterbend.is_some() {
        waterbend = Some(crate::game::artifacts::cost::WaterbendPayment {
            adjusted_generic: window.generic_due()?, taps: Vec::new(),
        });
        window.with_waterbend(&taps)?.plan(selection)?
    } else { window.plan(selection)? };
    host.clear_mana_reversibility(state, actor).map_err(Error::from)?;
    if spec.cost.tap_source {
        if host.temporary_activation_def(catalog, &ability.id).is_some() {
            host.pay_temporary_activation_tap(state, catalog, source, actor, &ability.id)?;
        } else {
            host.set_tapped(state, source, true).map_err(Error::from)?;
        }
    }
    if spec.cost.untap_source {
        host.set_tapped(state, source, false).map_err(Error::from)?;
    }
    let payment = commit_payment_with_receipt(host, state, catalog, actor, plan)?;
    let payer_cost = pay_payer_cost(host, state, catalog, actor, source, ability, spec, locked_life)?;
    if let Some(receipt) = &mut waterbend {
        if selected_waterbend(host, state, catalog, actor, source, spec, selection)? != taps {
            return Err(reject("Waterbend payment changed during funding"));
        }
        for (index, object) in taps.into_iter().enumerate() {
            let occurrence = u16::try_from(index).map_err(|_| reject("Waterbend count overflow"))?;
            let event = host.pay_selected_tap(state, catalog, object, actor, &ability.id, CostSlotId::WATERBEND, occurrence)?;
            receipt.taps.push((object, event));
        }
    }
    let spent = payment.amounts;
    let spent_sources = if crate::actions::uses_native_mana_receipts(host, state) {
        payment.sources.clone()
    } else {
        Vec::new()
    };
    let activation_price = price
        .map(|price| {
            let life_payment = if price.life == 0 {
                None
            } else {
                Some(host.pay_activation_life(
                    state,
                    catalog,
                    actor,
                    source,
                    &ability.id,
                    price.life,
                )?)
            };
            Ok::<_, Error>(PaidActivationPrice {
                option: price.id,
                life_payment,
            })
        })
        .transpose()?;
    if spec.cost.life_payment > 0 {
        host.pay_activation_life(state, catalog, actor, source, &ability.id, spec.cost.life_payment)?;
    }
    if spec.cost.energy_payment > 0 {
        pay_activation_energy(host, state, catalog, actor, spec.cost.energy_payment)?;
    }
    if let Some(required_power) = spec.cost.crew_power {
        let chosen: Vec<ObjectRef> = choice_values(selection, CREW_SLOT)
            .iter()
            .map(|value| match value {
                ChoiceValue::CostObject { object } => Ok(*object),
                _ => Err(reject("Expected an issued creature to tap for Crew")),
            })
            .collect::<Result<Vec<_>, Error>>()?;
        host.validate_crew_tap(
            &CharacteristicRead::with_host(state, catalog, host),
            actor,
            source,
            required_power,
            &chosen,
        )?;
        for (occurrence, object) in chosen.into_iter().enumerate() {
            if catalog.schema_version() >= 6 {
                let occ = u16::try_from(occurrence).map_err(|_| {
                    Error::new(ErrorCode::InvalidSelection, "Crew creature count overflow")
                })?;
                host.pay_power_cost_tap(state, catalog, object, actor, &ability.id, source, false, occ)?;
            } else {
                host.set_tapped(state, object, true).map_err(Error::from)?;
            }
        }
    }
    if let Some(required_power) = spec.requirements.saddle_threshold {
        let chosen: Vec<ObjectRef> = choice_values(selection, SADDLE_SLOT)
            .iter()
            .map(|value| match value {
                ChoiceValue::CostObject { object } => Ok(*object),
                _ => Err(reject("Expected an issued creature to tap for Saddle")),
            })
            .collect::<Result<Vec<_>, Error>>()?;
        host.validate_saddle_tap(
            &CharacteristicRead::with_host(state, catalog, host),
            actor,
            source,
            required_power,
            &chosen,
        )?;
        for (occurrence, object) in chosen.into_iter().enumerate() {
            let occ = u16::try_from(occurrence).map_err(|_| {
                Error::new(ErrorCode::InvalidSelection, "Saddle creature count overflow")
            })?;
            host.pay_power_cost_tap(state, catalog, object, actor, &ability.id, source, true, occ)?;
        }
    }
    let mut counter = host.pay_source_counter(
        state,
        actor,
        source,
        &ability.id,
        spec.requirements.source_counter,
    )?;
    if let Some(delta) = spec.cost.loyalty_delta {
        if delta < 0 || loyalty_x.is_some_and(|x| x != 0) {
            let amount = loyalty_x.unwrap_or_else(|| delta.unsigned_abs());
            let results = host.prepare_and_commit_counters(state, loyalty_x.is_some().then_some(catalog), None, vec![PaidCounterRemoval { payer: actor, ability: ability.id.clone(), slot: CostSlotId::SOURCE, subject: source, counter: CounterKind::Loyalty, amount }], Vec::new())?;
            let [actual_event] = results.as_slice() else {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "Loyalty counter payment did not publish a removal receipt",
                ));
            };
            if counter.is_none() {
                counter = Some(crate::game::artifacts::activation_requirements::PaidCounterCost {
                    object: source,
                    counter: CounterKind::Loyalty,
                    amount,
                    removal: *actual_event,
                });
            }
        } else if delta > 0 {
            host.prepare_and_commit_counters(state, Some(catalog), Some(actor), Vec::new(), vec![ResolvedCounterLeg { object: source, counter: CounterKind::Loyalty, direction: CounterDirection::Place, amount: delta as u32, cause: None }])?;
        }
    }
    let is_battlefield_loyalty =
        spec.access == ActivationAccess::BattlefieldController && is_loyalty_ability(spec);
    let loyalty_cap = if is_battlefield_loyalty {
        host.controlled_planeswalker_loyalty_cap(state, catalog, actor)?
    } else {
        1
    };
    record_activation_usage_with_caps(host,
        state,
        catalog.schema_version(),
        source,
        &ability.id,
        spec,
        is_battlefield_loyalty,
        loyalty_cap,
        extra_boast,
    )?;
    if catalog.schema_version() >= 3 && matches!(spec.access,
        ActivationAccess::BattlefieldController | ActivationAccess::BattlefieldAnyPlayer) {
        host
            .mark_permanent_activation(state, source)
            .map_err(Error::from)?;
    }
    Ok(CommittedStackSourceCosts {
        payer_cost,
        waterbend,
        spent,
        payment_sources: payment.sources,
        spent_sources,
        activation_price,
        counter,
    })
}

fn resolve_damage_source_witness(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    ability: &AbilityDefinition,
    modes: &[crate::game::artifacts::cost::ModeId],
) -> Result<Option<crate::game::events::DamageSource>, Error> {
    let parts = host.bound_mode_parts(ability, modes)?;
    if !parts
        .iter()
        .flat_map(|part| part.instructions)
        .any(|operation| operation.uses_damage_source())
    {
        return Ok(None);
    }
    host.damage_source_for_object(state, catalog, source)
        .map_err(Error::from)?
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Activated damage source has no exact live witness",
            )
        })
        .map(Some)
}

pub(crate) fn commit_source_departure(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    demand: &DepartureDemand,
) -> Result<Option<PaidObjectCost>, Error> {
    let cycling = spec.access == ActivationAccess::CyclingHand;
    let discarding = spec.cost.discard_source;
    let exiling = spec.cost.exile_source;
    let sacrificing = spec.cost.sacrifice_source;
    use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
    let returning = spec.requirements.source_payment == Some(ActivationSourcePayment::ReturnToOwnerHand);
    if !returning && !sacrificing && !exiling && !cycling && !discarding {
        return Ok(None);
    }
    if discarding {
        if catalog.schema_version() < 6 {
            return Err(reject(
                "Discarding the source as a cost requires schema version 6",
            ));
        }
        if cycling || exiling || sacrificing || spec.cost.tap_source || spec.cost.untap_source {
            return Err(reject(
                "Source discard cost cannot combine with cycling, exile, sacrifice, or tap",
            ));
        }
        if spec.access != ActivationAccess::HandOwner
            || !matches!(spec.result, ActivationResult::Stack)
        {
            return Err(reject(
                "Source discard cost requires a HandOwner stack activation",
            ));
        }
        let card = state.object(source).map_err(Error::from)?;
        if card.zone != Zone::Hand || card.owner != actor {
            return Err(reject(
                "Source discard cost requires the owner's card in hand",
            ));
        }
    }
    if exiling {
        if catalog.schema_version() < 6 {
            return Err(reject(
                "Exiling the source as a cost requires schema version 6",
            ));
        }
        if cycling || sacrificing || discarding {
            return Err(reject(
                "Source exile cost cannot combine with cycling discard or sacrifice",
            ));
        }
        if !matches!(
            spec.access,
            ActivationAccess::BattlefieldController
                | ActivationAccess::OwnGraveyard
                | ActivationAccess::GraveyardOwner
                | ActivationAccess::HandOwner
        ) {
            return Err(reject(
                "Source exile cost is unsupported for this activation zone",
            ));
        }
    }
    let (destination, operation) = if returning {
        (Zone::Hand, PaidDepartureKind::ReturnToOwnerHand)
    } else if cycling || discarding {
        (Zone::Graveyard, PaidDepartureKind::Discard)
    } else if exiling {
        (Zone::Exile, PaidDepartureKind::Exile)
    } else {
        (Zone::Graveyard, PaidDepartureKind::Sacrifice)
    };
    let proposal = ZoneProposal::for_object(state, source, destination, None).map_err(Error::from)?;
    if catalog.schema_version() < 3 {
        host.move_zone(state, catalog, proposal).map_err(Error::from)?;
        return Ok(None);
    }
    let arrival = host.move_zone_for_cost(
        state,
        catalog,
        proposal,
        DepartureCause::PaidCost {
            payer: actor,
            ability: ability.id.clone(),
            cost_slot: CostSlotId::SOURCE,
            operation,
        },
        demand.clone(),
    )
    .map_err(Error::from)?;
    Ok(Some(PaidObjectCost {
        slot: CostSlotId::SOURCE,
        occurrence: 0,
        object: source,
        departure_event: arrival.event,
        tap_paid: false,
    }))
}

fn build_activation_events(
    actor: SeatId,
    source: ObjectRef,
    ability_id: &crate::game::artifacts::AbilityId,
    cycling: bool,
    payer_cost: Option<crate::game::artifacts::activation_requirements::PayerCostReceipt>,
    source_payment: Option<PaidObjectCost>,
    waterbend: Option<crate::game::artifacts::cost::WaterbendPayment>,
    loyalty_x: Option<u32>,
    channel_x: Option<u32>,
    targets: &[crate::game::wire::Target],
    spent: ManaBundle,
    spent_sources: Vec<SpentManaPortion>,
) -> Result<Vec<EventKind>, Error> {
    let mut events = Vec::new();
    if cycling {
        let paid = source_payment
            .ok_or_else(|| reject("Cycling lacks its authoritative discard receipt"))?;
        events.push(EventKind::Cycled {
            seat: actor,
            source,
            ability: ability_id.clone(),
            discard_event: paid.departure_event,
        });
    }
    events.push(EventKind::AbilityActivated {
        equipment_attachment: None,
                payer_cost,
        permanent_types: Vec::new(),
        waterbend,
        loyalty_x,
        channel_x,
        seat: actor,
        source,
        ability: ability_id.clone(),
        targets: targets.to_vec(),
        spent,
        spent_sources,
    });
    Ok(events)
}

fn activate_stack(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    card_id: crate::game::artifacts::CardId,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let note = crate::actions::submitted_stack_note(state, actor, selection)?;
    let (targets, modes, mut declaration) =
        declare_stack_targets_and_costs(host, state, catalog, actor, source, ability, selection)?;
    let wards = host.prepare_ward_triggers(state, catalog, actor, &targets)?;
    host.ensure_random_discard_available(
        state,
        actor,
        source,
        ability.costs.as_ref(),
    )?;
    let source_costs = commit_stack_source_costs(host,
        state,
        catalog,
        actor,
        source,
        ability,
        spec,
        declaration.announced_x,
        &targets,
        selection,
    )?;
    declaration.waterbend = source_costs.waterbend;
    declaration.payer_cost = source_costs.payer_cost;
    let source_damage =
        resolve_damage_source_witness(host, state, catalog, source, ability, &modes)?;
    let demand = DepartureDemand {
        counters: ability.target_groups.iter().any(|group|
            group.count == crate::game::artifacts::action_targets::TargetCount::UpToSourceVerse)
            || matches!(ability.instructions.as_slice(), [
            crate::game::artifacts::Operation::InspectHandAndAct {
                action: crate::game::artifacts::instruction::HandInspectionAction::DiscardUpToVerse,
                ..
            }
        ])
            || (spec.cost.sacrifice_source && ability.instructions.iter().any(|op| {
            use crate::game::artifacts::instruction::SweepManaValue;
            matches!(op, crate::game::artifacts::Operation::DestroyByManaValue {
                bound: SweepManaValue::ChargeCounters | SweepManaValue::FuseCounters, ..
            })
        })),
        attachments: spec.requirements.source_payment == Some(
            crate::game::artifacts::activation_requirements::ActivationSourcePayment::ReturnToOwnerHand
        ) && ability.instructions.iter().any(|op| matches!(op,
            crate::game::artifacts::Operation::AddCountersToAttached {
                target: crate::game::artifacts::instruction::SourceAttachmentRelation::EnchantedObject,
                ..
            }
        )),
        damage: source_damage.is_some(),
        effective: catalog.schema_version() >= 4
            && (!targets.is_empty() || spec.cost.discard_source),
        ..DepartureDemand::default()
    };
    host.commit_life_payments(
        state,
        catalog,
        actor,
        source,
        ability,
        &declaration,
        None,
    )?;
    if spec.requirements.source_payment
        == Some(crate::game::artifacts::activation_requirements::ActivationSourcePayment::Exert)
    {
        host.exert_permanent(state, source).map_err(Error::from)?;
        host.publish_exerted(state, catalog, source, &ability.id)
            .map_err(Error::from)?
            .ok_or_else(|| reject("Exert payment requires a live battlefield source"))?;
    }
    if spec.requirements.source_payment == Some(
        crate::game::artifacts::activation_requirements::ActivationSourcePayment::PlaceMinusOneMinusOne,
    ) {
        // This mandatory self price has no object selector. It is paid even
        // when the permanent is untapped. UntapSource resolves on the stack.
        let subject = state.object(source).map_err(Error::from)?;
        if subject.controller != actor || subject.face_down || !state.player(actor)?.in_game {
            return Err(reject("Source counter payment requires its exact controlled permanent"));
        }
        let _ = host.prepare_and_commit_counters(state, Some(catalog), Some(actor), Vec::new(), vec![ResolvedCounterLeg { object: source, counter: CounterKind::MinusOneMinusOne, direction: CounterDirection::Place, amount: 1, cause: None }])?;
    }
    let source_payment =
        commit_source_departure(host, state, catalog, actor, source, ability, spec, &demand)?;
    let objects =
        host.commit_object_payment(state, catalog, actor, source, ability, &declaration, demand)?;
    let _ninjutsu_paid = host.commit_ninjutsu_costs(
        state, catalog, actor, source, ability, spec, selection,
    )?;
    let paid_cost = (catalog.schema_version() >= 3 || source_damage.is_some()).then(|| {
        PaidCostReceipt {
            payer: actor,
            announced_source: source,
            ability: ability.id.clone(),
            declaration,
            mana_spent: source_costs.spent,
            spent_sources: source_costs.payment_sources,
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects,
            source_damage,
            source_payment,
            counter: source_costs.counter,
            activation_price: source_costs.activation_price,
            granted_play: None,
        }
    });
    let events = build_activation_events(
        actor,
        source,
        &ability.id,
        spec.access == ActivationAccess::CyclingHand,
        source_costs.payer_cost,
        source_payment,
        paid_cost.as_ref().and_then(|paid| paid.declaration.waterbend.clone()),
        paid_cost.as_ref().filter(|_| ability.costs.as_ref().is_some_and(|cost| cost.loyalty_x))
            .and_then(|paid| paid.declaration.announced_x),
        paid_cost.as_ref()
            .filter(|_| host.is_hand_channel_damage_x(ability))
            .and_then(|paid| paid.declaration.announced_x),
        &targets,
        source_costs.spent,
        source_costs.spent_sources,
    )?;
    Ok(ActionOutcome {
        stack: Some(StackObject {
            controller: actor,
            kind: StackKind::ActivatedAbility,
            source: Some(source),
            program: ProgramRef {
                card: card_id,
                ability: Some(ability.id.clone()),
            },
            targets,
        }),
        provisional_cast: None,
        events,
        paid_cost,
        pending_land: None,
        note,
        wards,
    })
}

pub fn activate(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    ability_id: &str,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let (card_id, ability, spec) =
        lookup_activation(host, state, catalog, actor, source, ability_id, context)?;
    match &spec.result {
        ActivationResult::Mana(output) => {
            activate_mana(host, state, catalog, actor, source, &ability, &spec, output, selection)
        }
        ActivationResult::Stack => {
            activate_stack(host, state, catalog, actor, source, card_id, &ability, &spec, selection)
        }
    }
}

