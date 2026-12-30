//! Battlefield activations use one admission, payment and stack path.

use std::collections::BTreeSet;

use super::funding::{FundingGroup, FundingStep};
use super::modal_targets;
use super::payment::{PaymentPlan, PaymentWindow, Price};
use super::resources::SpendScope;
use super::targets::target_slots_in;
use super::{
    ActionOutcome, PaidCostReceipt, PriorityContext, TargetContext, announced_targets,
    choice_values, definition, live_player, reject,
};
use crate::game::artifacts::activation_requirements::{ActivationPriceOption, PaidActivationPrice};
use crate::game::artifacts::cost::{CostSlotId, PaidObjectCost};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationResult, ActivationSpec,
    ActivationTiming, CardType, Catalog, CounterKind, Keyword, ManaBundle, ManaOutput,
};
use crate::game::events::{
    DepartureCause, DepartureDemand, EventKind, PaidDepartureKind, ZoneProposal, can_pay_life,
    commit_mana_production_with_undo, damage_source_for_object, mana_modes, move_zone,
    move_zone_for_cost, pay_activation_life, prepare_mana_production, publish_action_event,
};
use crate::game::layers::{CharacteristicRead, effective_creature};
use crate::game::scheduler::{ProgramRef, StackKind, StackObject, priority_window_clock, turn};
use crate::game::state::{
    Card, ManaSourceLot, ObjectRef, Player, ReversibleManaStamp, SeatId, SpentManaPortion, State,
    Zone,
};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection,
};

pub(super) const OUTPUT_SLOT: &str = "mana_output";
const PRICE_SLOT: &str = "price_option";

/// Shared control-duration test for attack declarations and tap-symbol costs.
pub(crate) fn creature_can_attack_or_use_tap(
    state: &State,
    actor: SeatId,
    card: &Card,
    has_haste: bool,
) -> Result<bool, Error> {
    live_player(state, actor)?;
    Ok(card.controller == actor && (has_haste || state.controlled_since_own_turn_start(card)?))
}

fn other_zone_available(player: &Player, card: &Card, access: ActivationAccess) -> bool {
    let zone = match access {
        ActivationAccess::CyclingHand | ActivationAccess::HandOwner => Zone::Hand,
        ActivationAccess::OwnGraveyard | ActivationAccess::GraveyardOwner => Zone::Graveyard,
        ActivationAccess::ExileOwner => Zone::Exile,
        ActivationAccess::BattlefieldController => unreachable!(),
    };
    card.zone == zone
        && card.owner == player.id
        && card.physical.is_some()
        && card.known_to.contains(&player.id)
        && !card.face_down
}

fn is_loyalty_ability(spec: &ActivationSpec) -> bool {
    spec.requirements
        .source_counter
        .is_some_and(|cost| cost.counter == CounterKind::Loyalty)
}

fn loyalty_used_this_turn(
    state: &State,
    card: &Card,
    def: &crate::game::artifacts::CardDefinition,
) -> bool {
    def.abilities.iter().any(|other| {
        matches!(&other.kind, AbilityKind::Activated { activation } if is_loyalty_ability(activation))
            && state.activation_used_this_turn(card.reference(), &other.id)
    })
}

fn battlefield_available(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    card: &Card,
    spec: &ActivationSpec,
    ability: &crate::game::artifacts::AbilityId,
    context: Option<PriorityContext>,
) -> Result<bool, Error> {
    let loyalty = is_loyalty_ability(spec);
    if card.zone != Zone::Battlefield
        || card.controller != player.id
        || card.phased_out
        || card.face_down
        || (spec.cost.tap_source && card.tapped)
        || ((spec.timing == ActivationTiming::Sorcery || loyalty)
            && !context.is_some_and(PriorityContext::sorcery_timing))
    {
        return Ok(false);
    }
    if catalog.schema_version() >= 6
        && !crate::game::layers::activation_available(state, catalog, card.reference(), ability)?
    {
        return Ok(false);
    }
    if spec.requirements.limit.is_some()
        && state.activation_used_this_turn(card.reference(), ability)
    {
        return Ok(false);
    }
    let def = definition(catalog, card)?;
    if loyalty && loyalty_used_this_turn(state, card, def) {
        return Ok(false);
    }
    if spec.cost.tap_source && def.has_type(CardType::Creature) {
        let creature = effective_creature(state, catalog, card.reference())?.ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Missing creature characteristics")
        })?;
        if !creature_can_attack_or_use_tap(
            state,
            player.id,
            card,
            creature.has_keyword(Keyword::Haste),
        )? {
            return Ok(false);
        }
    }
    super::activation_requirements::holds(state, catalog, player.id, card, &spec.requirements)
}

pub(super) fn available(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    card: &Card,
    spec: &ActivationSpec,
    ability: &crate::game::artifacts::AbilityId,
    context: Option<PriorityContext>,
) -> Result<bool, Error> {
    if spec.access != ActivationAccess::BattlefieldController {
        if spec.timing == ActivationTiming::Sorcery
            && !context.is_some_and(PriorityContext::sorcery_timing)
        {
            return Ok(false);
        }
        return Ok(other_zone_available(player, card, spec.access));
    }
    battlefield_available(state, catalog, player, card, spec, ability, context)
}

fn available_mana_modes(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    source: ObjectRef,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let mut modes = mana_modes(state, catalog, player.id, source, output)?;
    modes.retain(|(_, bundle)| pool_accepts(player, *bundle));
    Ok(modes)
}

fn has_price_options(spec: &ActivationSpec) -> bool {
    !spec.requirements.price_options.is_empty()
}

fn resolve_price_mana<'a>(
    spec: &'a ActivationSpec,
    price: &'a Option<ActivationPriceOption>,
) -> &'a crate::game::artifacts::ManaCost {
    price.as_ref().map_or(&spec.cost.mana, |option| &option.mana)
}

fn read_mana_mode(
    player: &Player,
    modes: &[(ManaModeId, ManaBundle)],
    selection: &Selection,
) -> Result<(ManaModeId, ManaBundle), Error> {
    let choices = choice_values(selection, OUTPUT_SLOT);
    let selected = match (modes, choices) {
        ([only], []) => Some(*only),
        (_, [ChoiceValue::ManaOutput { mode }]) => modes
            .iter()
            .find(|(candidate, _)| candidate == mode)
            .copied(),
        _ => None,
    };
    selected
        .filter(|(_, bundle)| pool_accepts(player, *bundle))
        .ok_or_else(|| Error::new(ErrorCode::InvalidSelection, "Select an offered mana output"))
}

fn pool_accepts(player: &Player, bundle: ManaBundle) -> bool {
    player
        .mana
        .into_iter()
        .zip(bundle)
        .all(|(previous, added)| previous.checked_add(added).is_some())
}

pub(super) fn window<'a>(
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    window_for_price(
        state,
        player,
        catalog,
        card,
        spec,
        &spec.cost.mana,
        discovered,
    )
}

fn window_for_price<'a>(
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    mana: &crate::game::artifacts::ManaCost,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::for_player(
        state,
        player,
        catalog,
        SpendScope::Other,
        Price::new(mana, 0),
        discovered,
        spec.cost.reserves_source().then_some(card.reference()),
        catalog.schema_version() == 1,
    )
}

fn price_value(option: ActivationPriceOption) -> ChoiceValue {
    ChoiceValue::Option {
        id: format!("price_{}", option.id.0),
    }
}

fn price_is_available(
    state: &State,
    option: ActivationPriceOption,
    player: &Player,
) -> Result<bool, Error> {
    // Snow allocation remains a separate payment role. Never treat its units as generic.
    if option.snow != 0 {
        return Ok(false);
    }
    can_pay_life(state, player.id, option.life).map_err(Error::from)
}

fn selected_price(
    state: &State,
    spec: &ActivationSpec,
    player: &Player,
    selection: &Selection,
) -> Result<Option<ActivationPriceOption>, Error> {
    if !has_price_options(spec) {
        return Ok(None);
    }
    let [received] = choice_values(selection, PRICE_SLOT) else {
        return Err(reject("Select one issued activation price"));
    };
    for &option in &spec.requirements.price_options {
        if price_value(option) == *received && price_is_available(state, option, player)? {
            return Ok(Some(option));
        }
    }
    Err(reject("The selected activation price is unavailable"))
}

fn validate_price_option_receipt(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
    paid: &PaidCostReceipt,
    choice: PaidActivationPrice,
    activation: &ActivationSpec,
    invalid: impl Fn() -> Error,
) -> Result<(), Error> {
    let price = activation
        .requirements
        .price_options
        .get(usize::from(choice.option.0))
        .filter(|price| price.id == choice.option)
        .ok_or_else(&invalid)?;
    if price.snow != 0
        || paid
            .mana_spent
            .iter()
            .zip(price.mana.colored)
            .any(|(&spent, fixed)| spent < u32::from(fixed))
        || paid.mana_spent.into_iter().map(u64::from).sum::<u64>()
            != u64::from(price.mana.generic)
                + price.mana.colored.into_iter().map(u64::from).sum::<u64>()
    {
        return Err(invalid());
    }
    match (price.life, choice.life_payment) {
        (0, None) => Ok(()),
        (amount, Some(id))
            if amount != 0
                && entry.action_announcement.is_some_and(|announced| id.0 < announced.0)
                && crate::game::events::event_at(state, id).is_some_and(|event| {
                    matches!(
                        &event.kind,
                        EventKind::ActivationLifePaid {
                            seat,
                            source,
                            ability,
                            amount: observed,
                        } if *seat == paid.payer
                            && *source == paid.announced_source
                            && *ability == paid.ability
                            && *observed == amount
                    )
                }) =>
        {
            Ok(())
        }
        _ => Err(invalid()),
    }
}

pub(crate) fn validate_paid_activation_price(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    let invalid = || {
        Error::new(
            ErrorCode::InvalidState,
            "Activation price does not match its committed receipt",
        )
    };
    let paid = entry.paid_cost.as_ref();
    let choice = paid.and_then(|receipt| receipt.activation_price);
    let AbilityKind::Activated { activation } = &ability.kind else {
        return if choice.is_none() {
            Ok(())
        } else {
            Err(invalid())
        };
    };
    if !has_price_options(activation) {
        return if choice.is_none() {
            Ok(())
        } else {
            Err(invalid())
        };
    }
    let paid = paid.ok_or_else(invalid)?;
    let choice = choice.ok_or_else(invalid)?;
    validate_price_option_receipt(state, entry, paid, choice, activation, invalid)
}

fn available_price_slots(
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    discovered: &[FundingGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if !has_price_options(spec) {
        let payment = window(state, player, catalog, card, spec, discovered)?;
        return if payment.payable() {
            Ok(Some(payment.slots()?))
        } else {
            Ok(None)
        };
    }
    let mut slots = Vec::new();
    let mut options = Vec::new();
    for &choice in &spec.requirements.price_options {
        if !price_is_available(state, choice, player)? {
            continue;
        }
        let window =
            window_for_price(state, player, catalog, card, spec, &choice.mana, discovered)?;
        if window.payable() {
            options.push(price_value(choice));
            super::declaration::merge_payment_slots(&mut slots, window.slots()?);
        }
    }
    if options.is_empty() {
        return Ok(None);
    }
    slots.insert(
        0,
        ChoiceSlot {
            id: PRICE_SLOT.into(),
            min: 1,
            max: 1,
            options,
        },
    );
    Ok(Some(slots))
}

pub(super) fn quote_stack_payment(
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    discovered: &[FundingGroup],
    offer: &Offer,
    prefix: &Selection,
    mut required: Vec<ChoiceSlot>,
    complete: bool,
) -> Result<super::PaymentQuote, Error> {
    if has_price_options(spec) && choice_values(prefix, PRICE_SLOT).is_empty() {
        required.extend(
            offer
                .choices
                .iter()
                .filter(|slot| slot.id == PRICE_SLOT)
                .cloned(),
        );
        return Ok(super::PaymentQuote {
            next: required,
            can_finish: false,
            price: None,
            updates: Vec::new(),
        });
    }
    let choice = selected_price(state, spec, player, prefix)?;
    let mana = resolve_price_mana(spec, &choice);
    window_for_price(state, player, catalog, card, spec, mana, discovered)?.quote(
        prefix,
        &offer.choices,
        required,
        complete,
    )
}

pub(super) fn offer_choices(
    frame: &CharacteristicRead<'_>,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    ability: &AbilityDefinition,
    discovered: &[FundingGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let state = frame.state();
    let catalog = frame.catalog();
    let AbilityKind::Activated { activation: spec } = &ability.kind else {
        return Ok(None);
    };
    if !available(
        state,
        catalog,
        player,
        card,
        spec,
        &ability.id,
        Some(context),
    )? {
        return Ok(None);
    }
    match &spec.result {
        ActivationResult::Mana(output) => {
            let modes = available_mana_modes(state, catalog, player, card.reference(), output)?;
            if modes.is_empty() {
                return Ok(None);
            }
            let mut choices = Vec::new();
            if modes.len() > 1 {
                choices.push(ChoiceSlot {
                    id: OUTPUT_SLOT.into(),
                    min: 1,
                    max: 1,
                    options: modes
                        .into_iter()
                        .map(|(mode, _)| ChoiceValue::ManaOutput { mode })
                        .collect(),
                });
            }
            if spec.cost.costs_mana() {
                let payment = window(state, player, catalog, card, spec, discovered)?;
                if !payment.payable() {
                    return Ok(None);
                }
                choices.extend(payment.slots()?);
            }
            Ok(Some(choices))
        }
        ActivationResult::Stack => {
            let Some(payment) =
                available_price_slots(state, player, catalog, card, spec, discovered)?
            else {
                return Ok(None);
            };
            let context = TargetContext::announcing(player.id, card.reference());
            let target_options = if ability.modes.is_empty() {
                target_slots_in(frame, context, ability)?
            } else {
                modal_targets::offer(frame, context, ability)?
            };
            let Some(mut choices) = target_options else {
                return Ok(None);
            };
            if let Some(costs) = ability.costs.as_ref() {
                let Some(slots) =
                    super::object_payment::offer_slots(frame, player.id, card.reference(), costs)?
                else {
                    return Ok(None);
                };
                choices.extend(slots);
            }
            choices.extend(payment);
            choices.extend(super::stack_note_slot(state));
            Ok(Some(choices))
        }
    }
}

struct CommittedStackSourceCosts {
    spent: ManaBundle,
    payment_sources: Vec<SpentManaPortion>,
    spent_sources: Vec<SpentManaPortion>,
    activation_price: Option<PaidActivationPrice>,
    counter: Option<crate::game::artifacts::activation_requirements::PaidCounterCost>,
}

fn lookup_activation<'a>(
    state: &'a State,
    catalog: &'a Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability_id: &str,
    context: PriorityContext,
) -> Result<(&'a Player, &'a Card, &'a crate::game::artifacts::CardDefinition, &'a AbilityDefinition, &'a ActivationSpec), Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Activation source is stale"))?;
    let def = definition(catalog, card)?;
    let ability = def
        .abilities
        .iter()
        .find(|ability| ability.id == ability_id)
        .ok_or_else(|| reject("The activation no longer belongs to the source"))?;
    let AbilityKind::Activated { activation: spec } = &ability.kind else {
        return Err(reject("The selected ability cannot be activated"));
    };
    if !available(state, catalog, player, card, spec, &ability.id, Some(context))? {
        return Err(reject("The selected ability is no longer usable"));
    }
    Ok((player, card, def, ability, spec))
}

fn activate_mana(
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
    let modes = available_mana_modes(state, catalog, player, source, output)?;
    let (mode, bundle) = read_mana_mode(player, &modes, selection)?;
    let paid_input = if spec.cost.costs_mana() {
        let funding = super::funding::discover(state, catalog, player)?;
        let plan = window(state, player, catalog, card, spec, &funding)?.plan(selection)?;
        Some(commit_payment(state, catalog, actor, plan)?)
    } else {
        None
    };
    let event = produce(
        state,
        catalog,
        actor,
        FundingStep {
            source,
            ability: ability.id.clone(),
            mode,
            input: None,
            restriction: spec.spend_restriction,
            bundle,
            quoted_lots: None,
        },
        paid_input,
        true,
    )?;
    Ok(match event {
        Some(event) => ActionOutcome::complete(event),
        None => ActionOutcome {
            stack: None,
            provisional_cast: None,
            events: Vec::new(),
            paid_cost: None,
            pending_land: None,
            note: None,
        },
    })
}

fn declare_stack_targets_and_costs(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<(Vec<crate::game::wire::Target>, Vec<crate::game::artifacts::cost::ModeId>, crate::game::artifacts::cost::CostDeclaration), Error> {
    let target_context = TargetContext::announcing(actor, source);
    let (modes, targets) = if ability.modes.is_empty() {
        (
            Vec::new(),
            announced_targets(state, catalog, target_context, ability, selection)?,
        )
    } else {
        let chosen = modal_targets::declare(state, catalog, target_context, ability, selection)?;
        (chosen.modes, chosen.targets)
    };
    let mut declaration = super::object_payment::declare(
        &CharacteristicRead::new(state, catalog),
        actor,
        source,
        ability.costs.as_ref(),
        selection,
        super::declaration::Terms::default(),
    )?;
    modal_targets::record_modes(&mut declaration, ability, modes.clone());
    Ok((targets, modes, declaration))
}

fn commit_stack_source_costs(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    selection: &Selection,
) -> Result<CommittedStackSourceCosts, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Activation source is stale"))?;
    let funding = super::funding::discover(state, catalog, player)?;
    let price = selected_price(state, spec, player, selection)?;
    let mana = resolve_price_mana(spec, &price);
    let plan = window_for_price(state, player, catalog, card, spec, mana, &funding)?.plan(selection)?;
    state.clear_mana_reversibility(actor).map_err(Error::from)?;
    if spec.cost.tap_source {
        state.set_tapped(source, true).map_err(Error::from)?;
    }
    let payment = commit_payment_with_receipt(state, catalog, actor, plan)?;
    let spent = payment.amounts;
    let spent_sources = if super::uses_native_mana_receipts(state) {
        payment.sources.clone()
    } else {
        Vec::new()
    };
    let activation_price = price
        .map(|price| {
            let life_payment = if price.life == 0 {
                None
            } else {
                Some(pay_activation_life(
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
    let counter = super::activation_requirements::pay_source_counter(
        state,
        actor,
        source,
        &ability.id,
        spec.requirements.source_counter,
    )?;
    if spec.requirements.limit.is_some()
        || (spec.access == ActivationAccess::BattlefieldController && is_loyalty_ability(spec))
    {
        state.record_activation_use(source, &ability.id)?;
    }
    if catalog.schema_version() >= 3 && spec.access == ActivationAccess::BattlefieldController {
        state
            .mark_permanent_activation(source)
            .map_err(Error::from)?;
    }
    Ok(CommittedStackSourceCosts {
        spent,
        payment_sources: payment.sources,
        spent_sources,
        activation_price,
        counter,
    })
}

fn resolve_damage_source_witness(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    ability: &AbilityDefinition,
    modes: &[crate::game::artifacts::cost::ModeId],
) -> Result<Option<crate::game::events::DamageSource>, Error> {
    let parts = modal_targets::bound_mode_parts(ability, modes)?;
    if !parts
        .iter()
        .flat_map(|part| part.instructions)
        .any(|operation| operation.uses_damage_source())
    {
        return Ok(None);
    }
    damage_source_for_object(state, catalog, source)
        .map_err(Error::from)?
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Activated damage source has no exact live witness",
            )
        })
        .map(Some)
}

fn commit_source_departure(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    demand: &DepartureDemand,
) -> Result<Option<PaidObjectCost>, Error> {
    let cycling = spec.access == ActivationAccess::CyclingHand;
    if !spec.cost.sacrifice_source && !cycling {
        return Ok(None);
    }
    let proposal = ZoneProposal::for_object(state, source, Zone::Graveyard, None).map_err(Error::from)?;
    if catalog.schema_version() < 3 {
        move_zone(state, catalog, proposal).map_err(Error::from)?;
        return Ok(None);
    }
    let arrival = move_zone_for_cost(
        state,
        catalog,
        proposal,
        DepartureCause::PaidCost {
            payer: actor,
            ability: ability.id.clone(),
            cost_slot: CostSlotId::SOURCE,
            operation: if cycling {
                PaidDepartureKind::Discard
            } else {
                PaidDepartureKind::Sacrifice
            },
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
    source_payment: Option<PaidObjectCost>,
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
        seat: actor,
        source,
        ability: ability_id.clone(),
        targets: targets.to_vec(),
        spent,
        spent_sources,
    });
    Ok(events)
}

fn activate_stack(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    card_id: crate::game::artifacts::CardId,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let note = super::submitted_stack_note(state, actor, selection)?;
    let (targets, modes, declaration) =
        declare_stack_targets_and_costs(state, catalog, actor, source, ability, selection)?;
    let source_costs =
        commit_stack_source_costs(state, catalog, actor, source, ability, spec, selection)?;
    let source_damage =
        resolve_damage_source_witness(state, catalog, source, ability, &modes)?;
    let demand = DepartureDemand {
        damage: source_damage.is_some(),
        effective: catalog.schema_version() >= 4 && !targets.is_empty(),
        ..DepartureDemand::default()
    };
    let source_payment =
        commit_source_departure(state, catalog, actor, source, ability, spec, &demand)?;
    let objects =
        super::object_payment::commit(state, catalog, actor, source, ability, &declaration, demand)?;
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
        source_payment,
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
    })
}

pub(super) fn activate(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    ability_id: &str,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let (_, _, def, ability, spec) =
        lookup_activation(state, catalog, actor, source, ability_id, context)?;
    let card_id = def.id.clone();
    let ability = ability.clone();
    let spec = spec.clone();
    match &spec.result {
        ActivationResult::Mana(output) => {
            activate_mana(state, catalog, actor, source, &ability, &spec, output, selection)
        }
        ActivationResult::Stack => {
            activate_stack(state, catalog, actor, source, card_id, &ability, &spec, selection)
        }
    }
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
    let [candidate] = printed.abilities.as_slice() else {
        return Ok(false);
    };
    Ok(candidate.id == ability
        && matches!(
            &candidate.kind,
            AbilityKind::Activated { activation }
                if activation.timing == ActivationTiming::Priority
                    && activation.cost.tap_source
                    && !activation.cost.sacrifice_source
                    && !activation.cost.costs_mana()
                    && matches!(&activation.result, ActivationResult::Mana(ManaOutput::FixedBundle(produced))
                        if *produced == bundle)
        ))
}

pub(crate) fn can_ignore_ordinary_mana(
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
    let Some(spec) = definition.abilities.iter().find_map(|entry| {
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
        prepare_mana_production(state, catalog, &proposal, &BTreeSet::new())
            .map_err(Error::from)?
            .can_ignore_in_priority(),
    )
}

pub(super) fn undo_source(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Option<ObjectRef>, Error> {
    Ok(latest_reversible(state, catalog, actor)?.map(|(lot, _)| lot.source))
}

fn latest_reversible<'a>(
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
    let clock = priority_window_clock(state);
    let Ok(card) = state.object(lot.source) else {
        return Ok(None);
    };
    let pool = live_player(state, actor)?.mana;
    if stamp.turn_sequence != clock.turn.turn_sequence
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

pub(super) fn undo(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
) -> Result<ActionOutcome, Error> {
    let Some((lot, stamp)) = latest_reversible(state, catalog, actor)? else {
        return Err(reject("There is no valid latest reversible mana source"));
    };
    if lot.source != source {
        return Err(reject(
            "Only the latest reversible mana source can be undone",
        ));
    }
    let snow = lot.snow;
    let stamp = stamp.clone();
    let bundle = state
        .undo_reversible_mana(actor, source, &stamp)
        .map_err(Error::from)?;
    Ok(ActionOutcome::complete(EventKind::ManaUndone {
        seat: actor,
        source,
        ability: stamp.ability,
        bundle,
        snow,
    }))
}

fn produce(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    selected: FundingStep,
    paid_input: Option<ManaBundle>,
    direct: bool,
) -> Result<Option<EventKind>, Error> {
    let input_spent = if let Some(color) = selected.input {
        debug_assert!(paid_input.is_none());
        let mut pool = live_player(state, actor)?.mana;
        pool[color.index()] = pool[color.index()].checked_sub(1).ok_or_else(|| {
            reject("The planned mana input is absent before this source activates")
        })?;
        let mut spent = [0; 6];
        spent[color.index()] = 1;
        if catalog.schema_version() >= 4 {
            state
                .spend_mana(actor, spent, [0; 6])
                .map_err(Error::from)?;
        } else {
            state.set_mana(actor, pool).map_err(Error::from)?;
        }
        Some(spent)
    } else {
        paid_input
    };
    let reversible = if direct && input_spent.is_none() && catalog.schema_version() >= 3 {
        let card = state.object(selected.source).map_err(Error::from)?;
        if basic_fixed_mana(catalog, card, &selected.ability, selected.bundle)? {
            let clock = priority_window_clock(state);
            Some(ReversibleManaStamp {
                ability: selected.ability.clone(),
                turn_sequence: clock.turn.turn_sequence,
                step: turn(state).step,
                priority_epoch: clock.priority_epoch,
                before_pool: live_player(state, actor)?.mana,
                previous_activation_turn: card.last_activation_turn,
            })
        } else {
            None
        }
    } else {
        None
    };
    if reversible.is_none() {
        state.clear_mana_reversibility(actor).map_err(Error::from)?;
    }
    if catalog.schema_version() >= 4 {
        let production = prepare_mana_production(
            state,
            catalog,
            &selected.proposal(actor, input_spent),
            &BTreeSet::new(),
        )
        .map_err(Error::from)?;
        if selected
            .quoted_lots
            .as_ref()
            .is_some_and(|quoted| quoted.as_slice() != production.lots())
        {
            return Err(reject(
                "The funded source's live production differs from the quoted lots",
            ));
        }
        commit_mana_production_with_undo(state, catalog, production, reversible)
            .map_err(Error::from)?;
        return Ok(None);
    }
    state
        .set_tapped(selected.source, true)
        .map_err(Error::from)?;
    state
        .add_mana(actor, selected.bundle)
        .map_err(Error::from)?;
    if catalog.schema_version() >= 3 {
        state
            .mark_permanent_activation(selected.source)
            .map_err(Error::from)?;
        if selected.bundle != [0; 6] {
            state
                .record_mana_lot(
                    actor,
                    ManaSourceLot {
                        source: selected.source,
                        bundle: selected.bundle,
                        reversible,
                        restriction: selected.restriction,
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
            .find(|&color| selected.bundle[color.index()] == 1)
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
        bundle: selected.bundle,
        input_spent,
        restriction: None,
        snow: false,
        treasure: false,
    }))
}

pub(super) fn commit_payment(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    plan: PaymentPlan,
) -> Result<ManaBundle, Error> {
    Ok(commit_payment_with_receipt(state, catalog, actor, plan)?.amounts)
}

pub(super) struct CommittedManaPayment {
    pub amounts: ManaBundle,
    pub sources: Vec<SpentManaPortion>,
}

pub(super) fn commit_payment_with_receipt(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    plan: PaymentPlan,
) -> Result<CommittedManaPayment, Error> {
    for step in plan.steps {
        if let Some(event) = produce(state, catalog, actor, step, None, false)? {
            publish_action_event(state, catalog, event).map_err(Error::from)?;
        }
    }
    let pool = live_player(state, actor)?.mana;
    if !(0..6)
        .all(|color| pool[color].checked_sub(plan.spent[color]) == Some(plan.remaining[color]))
    {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Quoted balance differs from committed funding",
        ));
    }
    let sources = if state.rules_profile().edition()
        == crate::game::rules_profile::RulesEdition::StateAuthority
    {
        state.spend_mana_with_receipt(actor, plan.spent, plan.restricted_spent)?
    } else if catalog.schema_version() >= 4 {
        state
            .spend_mana(actor, plan.spent, plan.restricted_spent)
            .map_err(Error::from)?;
        Vec::new()
    } else {
        state.set_mana(actor, plan.remaining).map_err(Error::from)?;
        Vec::new()
    };
    Ok(CommittedManaPayment {
        amounts: plan.spent,
        sources,
    })
}
