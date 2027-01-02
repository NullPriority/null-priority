//! Priority legality, quote computation, and commitment orchestration extracted
//! from `np-rules-native`'s `game::actions` module.

use std::collections::{BTreeMap, BTreeSet};

use np_card_program::artifacts::cast_permissions::{AlternativeCastCondition, CastMethod};
use np_card_program::artifacts::cost::{CostPaymentModifier, CostSlotId, CostSpec};
use np_card_program::artifacts::{
    AbilityKind, ActivationAccess, ActivationResult, CardDefinition, CardType, ManaColor,
    TargetRequirement,
};
use np_rules_actions_casting::data_ext::{CardDefinitionExt as _, LiveAbilityPrograms};
use np_rules_actions_casting::{
    activation, cast_offers, cast_paths, exile_for_later, fixed_alternate, harmonize, land_entry,
    library_top_life, prepared_cast,
};
use np_rules_actions_payment::cast_costs::{self, buyback_price};
use np_rules_actions_payment::payment::{PaymentQuote, PaymentWindow, Price, QuoteDomainUpdate, QuotedSlotDomain};
use np_rules_actions_payment::resolution_payment::{self, PreparedWard};
use np_rules_actions_payment::resources::{self, SpendScope};
use np_rules_actions_payment::{colored_life, convoke, funding, object_payment, printed_symbol, rooms, splice};
use np_rules_actions_targets::actions::{declaration, grouped_targets, modal_targets, targets};
use np_rules_events_core as ev_core;
use np_rules_events_domains as ev_domains;
use np_rules_events_occurrences as ev_occ;
use np_rules_events_zones as ev_zones;
use np_rules_events_zones::events::zone::ZoneProposalExt as _;
use np_rules_layers::{self as layers, CharacteristicFactsExt as _};
use np_rules_state::{
    CardExt as _, StateManaPureExt as _, StateObjectFormsExt as _,
    StateObjectFormsPureExt as _, StateObjectsPureExt as _, StatePlayPermissionsExt as _,
    StatePlayPermissionsPureExt as _, StatePreparationExt as _, StatePureExt as _,
};
use np_rules_state_data::actions::StackNote;
use np_rules_state_data::artifacts::activation_requirements::{PaidActivationPrice, PriceOptionId};
use np_rules_state_data::artifacts::cost::{
    CostDeclaration, ObjectCostChoice, PaidCostReceipt, PaidGrantedPlay, PaidObjectCost,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{
    EventId, EventKind, OfferingPayment, ZoneArrival, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::child_cast::{ChildMana, ChildQuote};
use np_rules_state_data::scheduler::{ProgramRef, StackKind, StackObject};
use np_rules_state_data::state::{
    Card, ConsumedPlayPermission, FaceDownForm, FaceState, ManaPool, ObjectId, ObjectRef,
    PlayPermissionId, Player, SeatId, SpentManaPortion, State, Zone,
};
use np_rules_state_data::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Offer, OfferId, Selection,
    Target,
};

pub use np_rules_actions_casting::land_entry::PendingLandPlay;
pub use np_rules_actions_targets::actions::{ActionAdvice, PriorityContext};
pub use np_rules_actions_targets::actions::targets::{TargetContext, target_index};

use crate::hosts;
use crate::{ActionsAdapter, ActionsHostCallbacks};

type ZoneDraft = ev_zones::events::zone::ZoneDraft;
type ZoneProgress = ev_zones::events::zone::ZoneProgress;
type DepartureDemand = ev_zones::events::DepartureDemand;

pub struct ActionOutcome<P> {
    pub stack: Option<StackObject>,
    pub provisional_cast: Option<P>,
    pub events: Vec<EventKind>,
    pub paid_cost: Option<PaidCostReceipt>,
    pub pending_land: Option<PendingLandPlay>,
    pub note: Option<StackNote>,
    pub wards: Vec<PreparedWard>,
}

const NOTE_SLOT: &str = "note";
const GIFT_PROMISE: &str = "gift_recipient";

impl<P> ActionOutcome<P> {
    pub fn complete(event: EventKind) -> Self {
        Self {
            stack: None,
            provisional_cast: None,
            events: vec![event],
            paid_cost: None,
            pending_land: None,
            note: None,
            wards: Vec::new(),
        }
    }
}

fn stack_note_slot<C: ActionsHostCallbacks>(cb: &C, state: &State) -> Option<ChoiceSlot> {
    cb.is_state_authority(state).then(|| ChoiceSlot {
        id: NOTE_SLOT.into(),
        min: 0,
        max: 1,
        options: vec![ChoiceValue::NonEmptyText],
    })
}

fn submitted_stack_note<C: ActionsHostCallbacks>(
    cb: &C,
    state: &State,
    author: SeatId,
    selection: &Selection,
) -> Result<Option<StackNote>, Error> {
    match choice_values(selection, NOTE_SLOT) {
        [] => Ok(None),
        [value @ ChoiceValue::Text { text }]
            if stack_note_slot(cb, state).is_some_and(|slot| slot.accepts(value)) =>
        {
            Ok(Some(StackNote {
                author,
                text: text.clone(),
            }))
        }
        _ => Err(Error::new(
            ErrorCode::InvalidSelection,
            "Expected one offered nonblank stack note",
        )),
    }
}

pub fn uses_native_mana_receipts<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
) -> bool {
    np_rules_actions_targets::actions::uses_native_mana_receipts(host, state)
}

pub fn uses_native_prepayment_placement<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
) -> bool {
    np_rules_actions_targets::actions::uses_native_prepayment_placement(host, state)
}

pub(crate) fn reject(message: &str) -> Error {
    Error::new(ErrorCode::IllegalAction, message)
}

fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
    catalog.card(&card.definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            format!("Missing native definition for {}", card.definition),
        )
    })
}

fn harmonize_funding_for<'a>(
    groups: &'a [funding::FundingGroup],
    choice: Option<np_rules_actions_payment::host::HarmonizeChoice>,
) -> std::borrow::Cow<'a, [funding::FundingGroup]> {
    let Some(chosen) = choice else {
        return std::borrow::Cow::Borrowed(groups);
    };
    std::borrow::Cow::Owned(
        groups
            .iter()
            .filter(|g| g.source.id != chosen.subject.id)
            .cloned()
            .collect(),
    )
}

fn live_player(state: &State, seat: SeatId) -> Result<&Player, Error> {
    state
        .player(seat)
        .ok()
        .filter(|player| player.in_game)
        .ok_or_else(|| reject("The acting seat is no longer in the game"))
}

fn add_offer(
    offers: &mut Vec<Offer>,
    action: Action,
    choices: Vec<ChoiceSlot>,
) -> Result<(), Error> {
    let id = u32::try_from(offers.len() + 1)
        .ok()
        .filter(|id| *id < u32::MAX)
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Priority offer ID space exhausted"))?;
    offers.push(Offer {
        id: OfferId(id),
        action,
        choices,
    });
    Ok(())
}

pub fn spell_cost_blocker_for_method<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    cost: &CostSpec,
    hybrid: Option<ManaColor>,
    printed_symbol: bool,
    method: CastMethod,
) -> Result<Option<&'static str>, Error> {
    np_rules_actions_targets::actions::spell_cost_blocker_for_method(
        host,
        cost,
        hybrid,
        printed_symbol,
        method,
    )
}

fn spell_payment<'a>(
    state: &State,
    player: &Player,
    catalog: &Catalog,
    price: Price,
    scope: SpendScope,
    sources: &'a [funding::FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::for_player(
        state,
        player,
        catalog,
        scope,
        price.spending_demand(scope),
        sources,
        None,
        catalog.schema_version() == 1,
    )
}

fn verify_single_zone_arrival(
    arrivals: &[ZoneArrival],
    source: ObjectRef,
    destination: Zone,
    count_error: &str,
    mismatch_error: &str,
) -> Result<ZoneArrival, Error> {
    np_rules_actions_targets::actions::verify_single_zone_arrival(
        arrivals,
        source,
        destination,
        count_error,
        mismatch_error,
    )
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn commit_permitted_draft<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    permission: Option<PlayPermissionId>,
    ready: ZoneDraft,
    destination: Zone,
    count_error: &str,
    mismatch_error: &str,
) -> Result<(ZoneArrival, Option<ConsumedPlayPermission>), Error> {
    let (arrivals, consumed) = if let Some(id) = permission {
        let prepared = state.prepare_play_permission(actor, source, id)?;
        let consumed = state.consume_play_permission(prepared)?;
        let arrivals = ev_zones::events::zone::commit_permitted_zone_change(
            host.0.events_zones_host(),
            state,
            catalog,
            ready,
            consumed.clone(),
        )?;
        (arrivals, Some(consumed))
    } else {
        (
            ev_zones::events::zone::commit_zone_change(
                host.0.events_zones_host(),
                state,
                catalog,
                ready,
            )?,
            None,
        )
    };
    let arrival =
        verify_single_zone_arrival(&arrivals, source, destination, count_error, mismatch_error)?;
    Ok((arrival, consumed))
}

pub fn flashback_life_payment(card_def: &CardDefinition, method: CastMethod) -> u32 {
    np_rules_actions_targets::actions::flashback_life_payment(card_def, method)
}

pub fn expected_flashback_life_total(
    catalog: &Catalog,
    cost: Option<&CostSpec>,
    declaration: &CostDeclaration,
    flashback_life: u32,
) -> Result<u32, Error> {
    np_rules_actions_targets::actions::expected_flashback_life_total(
        catalog,
        cost,
        declaration,
        flashback_life,
    )
}

pub fn commit_flashback_life_payment<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    spell: ObjectRef,
    total: u32,
) -> Result<EventId, Error> {
    np_rules_actions_targets::actions::commit_flashback_life_payment(
        host, state, catalog, actor, spell, total,
    )
}

pub(crate) fn buyback_object_slots<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    price: cast_costs::BuybackPrice<'_>,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if price.life() > 0
        && !ev_domains::life::can_pay_life_with_catalog(
            state,
            catalog,
            host.0.events_domains_host(),
            actor,
            price.life(),
        )
        .map_err(Error::from)?
    {
        return Ok(None);
    }
    let frame = np_rules_actions_payment::layers::CharacteristicRead::new(host, state, catalog);
    object_payment::offer_slots(&frame, actor, source, &price.object_spec())
}

fn delve_cost_slot_id(spec: Option<&CostSpec>, method: CastMethod) -> Result<CostSlotId, Error> {
    np_rules_actions_targets::actions::delve_cost_slot_id(spec, method)
}

pub(crate) fn max_modifier_generic_discount(slots: &[ChoiceSlot]) -> i64 {
    let mut tap_ids = BTreeSet::new();
    let mut delve_ids = BTreeSet::new();
    for slot in slots {
        let target = if slot.id == object_payment::DELVE_SLOT {
            &mut delve_ids
        } else if object_payment::is_modifier_slot(&slot.id) {
            &mut tap_ids
        } else {
            continue;
        };
        for option in &slot.options {
            if let ChoiceValue::CostObject { object } = option {
                target.insert(object.id);
            }
        }
    }
    i64::try_from(tap_ids.len())
        .unwrap_or(i64::MAX)
        .saturating_add(i64::try_from(delve_ids.len()).unwrap_or(i64::MAX))
}

#[allow(clippy::too_many_arguments)]
fn can_complete_convoke(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    price: Price,
    scope: SpendScope,
    funding: &[funding::FundingGroup],
    slot: &ChoiceSlot,
    excluded: &BTreeSet<ObjectId>,
    funding_ids: &BTreeSet<ObjectId>,
) -> Result<bool, Error> {
    Ok(convoke::affordable(price, slot, excluded, funding_ids, |price, selected| {
        let fuel: Vec<_> = funding
            .iter()
            .filter(|group| !selected.iter().any(|object| object.id == group.source.id))
            .cloned()
            .collect();
        Ok(spell_payment(state, player, catalog, price, scope, &fuel)?.payable())
    })?
    .is_some())
}

fn has_modifier_choices(plan: &object_payment::ModifierPaymentDeclaration) -> bool {
    !plan.convoke.is_empty() || !plan.delve.is_empty() || !plan.improvise.is_empty()
}

fn reserve_modifier_objects<'a>(
    fuel: &'a [funding::FundingGroup],
    plan: &object_payment::ModifierPaymentDeclaration,
) -> std::borrow::Cow<'a, [funding::FundingGroup]> {
    if !has_modifier_choices(plan) {
        return std::borrow::Cow::Borrowed(fuel);
    }
    let spent = plan
        .improvise
        .iter()
        .chain(&plan.delve)
        .copied()
        .chain(plan.convoke.iter().map(|(source, _)| *source))
        .map(|source| source.id)
        .collect::<BTreeSet<_>>();
    std::borrow::Cow::Owned(
        fuel.iter()
            .filter(|group| !spent.contains(&group.source.id))
            .cloned()
            .collect(),
    )
}

pub(crate) fn read_modifier_payments<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    modifiers: &[CostPaymentModifier],
    selection: &Selection,
) -> Result<object_payment::ModifierPaymentDeclaration, Error> {
    let has_any_input = selection
        .choices
        .iter()
        .any(|input| object_payment::is_modifier_slot(&input.slot) && !input.values.is_empty());
    if !has_any_input {
        return Ok(object_payment::ModifierPaymentDeclaration::default());
    }
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Payment modifier slots require schema version 6",
        ));
    }
    if modifiers.is_empty() {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "This spell does not admit Convoke, Delve, or Improvise payments",
        ));
    }
    let read_objects = |slot: &str, label: &str| -> Result<Vec<ObjectRef>, Error> {
        choice_values(selection, slot)
            .iter()
            .map(|value| match value {
                ChoiceValue::CostObject { object } => Ok(*object),
                _ => Err(Error::new(ErrorCode::InvalidSelection, label)),
            })
            .collect()
    };
    let convoke = choice_values(selection, object_payment::CONVOKE_SLOT)
        .iter()
        .map(|choice| {
            convoke::read_choice(choice)
                .ok_or_else(|| reject("Expected one issued creature and payment color for Convoke"))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let delve = read_objects(
        object_payment::DELVE_SLOT,
        "Expected an issued graveyard card to exile for Delve",
    )?;
    let improvise = read_objects(
        object_payment::IMPROVISE_SLOT,
        "Expected an issued artifact to tap for Improvise",
    )?;
    let frame = np_rules_actions_payment::layers::CharacteristicRead::new(host, state, catalog);
    object_payment::declare_modifier_payments(
        &frame, actor, source, modifiers, convoke, delve, improvise,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn seal_paid_cost_receipt<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    payer: SeatId,
    announced_source: ObjectRef,
    ability: String,
    declaration: CostDeclaration,
    mana_spent: ManaPool,
    spent_sources: Vec<SpentManaPortion>,
    default_destination: Option<Zone>,
    intrinsic_counter_prohibition: bool,
    objects: Vec<PaidObjectCost>,
    activation_price: Option<PaidActivationPrice>,
    cost: Option<&CostSpec>,
    granted_play: Option<PaidGrantedPlay>,
) -> Result<PaidCostReceipt, Error> {
    np_rules_actions_targets::actions::seal_paid_cost_receipt(
        host,
        payer,
        announced_source,
        ability,
        declaration,
        mana_spent,
        spent_sources,
        default_destination,
        intrinsic_counter_prohibition,
        objects,
        activation_price,
        cost,
        granted_play,
    )
}

fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
    selection
        .choices
        .iter()
        .find(|entry| entry.slot == slot)
        .map_or(&[], |entry| entry.values.as_slice())
}

pub fn promised_opponent(
    actor: SeatId,
    seats: impl Iterator<Item = SeatId>,
    cost: Option<&CostSpec>,
    values: &[ChoiceValue],
) -> Result<Option<SeatId>, Error> {
    np_rules_actions_targets::actions::promised_opponent(actor, seats, cost, values)
}

pub fn is_legal_target<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    np_rules_actions_targets::actions::is_legal_target(
        host,
        state,
        catalog,
        actor,
        requirement,
        target,
    )
}

pub fn requires_declaration_quote<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    offer: &Offer,
) -> bool {
    np_rules_actions_targets::actions::requires_declaration_quote(host, offer)
}

pub fn offer_quote_dependencies<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    offer: &Offer,
) -> Vec<(String, Vec<String>)> {
    np_rules_actions_targets::actions::offer_quote_dependencies(host, offer)
}

pub fn offer_advice<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    offer: &Offer,
) -> Result<Option<ActionAdvice>, Error> {
    let player = live_player(state, actor)?;
    match &offer.action {
        Action::TurnFaceUp { source } => Ok(state
            .face_up_special_action_price(host.0.state_host(), catalog, actor, *source)
            .map(|cost| ActionAdvice {
                is_mana: false,
                tap_source: false,
                sacrifice_source: false,
                mana_cost: Some(Price::new(&cost, 0).advice()),
            })),
        Action::Cast { source, ability } => {
            let card = state.object(*source).map_err(Error::from)?;
            Ok(cast_costs::offered_quote(
                host,
                state,
                catalog,
                player,
                hosts::rt_prio_to_p(context),
                card,
                ability,
                offer,
            )?
            .map(|quote| ActionAdvice {
                is_mana: false,
                tap_source: false,
                sacrifice_source: false,
                mana_cost: Some(quote.price.advice()),
            }))
        }
        Action::Activate { source, ability } => {
            let card = state.object(*source).map_err(Error::from)?;
            if state.synthetic_token_form(card.reference()).is_some() {
                return Ok(None);
            }
            Ok(definition(catalog, card)?
                .live_programs(card)
                .iter()
                .find(|entry| entry.id == *ability)
                .and_then(|entry| match &entry.kind {
                    AbilityKind::Activated { activation } => Some(ActionAdvice {
                        is_mana: matches!(activation.result, ActivationResult::Mana(_)),
                        tap_source: activation.cost.tap_source,
                        sacrifice_source: activation.cost.sacrifice_source,
                        mana_cost: Some(Price::new(&activation.cost.mana, 0).advice()),
                    }),
                    _ => None,
                }))
        }
        _ => Ok(None),
    }
}

/// A special action has neither a spell nor an activated-ability spending
/// purpose. Mana payment does not use the spell price or its adjustments.
fn face_up_special_action_payment<'a, C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    source: ObjectRef,
    funding: &'a [funding::FundingGroup],
) -> Result<Option<PaymentWindow<'a>>, Error> {
    let Some(price) =
        state.face_up_special_action_price(host.0.state_host(), catalog, player.id, source)
    else {
        return Ok(None);
    };
    let window = PaymentWindow::for_player(
        state,
        player,
        catalog,
        SpendScope::Context(resources::SpendContext::for_turn_face_up(
            layers::current_characteristics(host.0.layer_host(), state, catalog, source)?
                .is_some_and(|facts| facts.has_type(CardType::Creature)),
        )),
        Price::new(&price, 0),
        funding,
        None,
        false,
    )?;
    Ok(window.payable().then_some(window))
}

fn turn_special_action_up<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    selection: &Selection,
) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
    let player = live_player(state, actor)?;
    let funding = funding::discover(host, state, catalog, player)?;
    let window = face_up_special_action_payment(host, state, catalog, player, source, &funding)?
        .ok_or_else(|| reject("This permanent cannot turn face up"))?;
    let plan = window.plan(selection)?;
    state.clear_mana_reversibility(actor).map_err(Error::from)?;
    let payment =
        activation::commit_payment_with_receipt(host, state, catalog, actor, hosts::p_plan_to_c(plan))?;
    let price = state
        .face_up_special_action_price(host.0.state_host(), catalog, actor, source)
        .ok_or_else(|| reject("Face-down source changed during payment"))?;
    if !ev_domains::mana_production::exact_mana_cost_payment(&payment.amounts, &price) {
        return Err(reject(
            "Face-up payment does not cover the required mana cost",
        ));
    }
    if state.face_down_form(source) == Some(FaceDownForm::Disguise) {
        state.turn_disguise_face_up(host.0.state_host(), catalog, actor, source)?;
    } else {
        host.0
            .effects_turn_manifested_face_up(state, catalog, actor, source)?;
    }
    let facts = layers::current_characteristics(host.0.layer_host(), state, catalog, source)?
        .ok_or_else(|| reject("Turned permanent is unavailable"))?;
    Ok(ActionOutcome::complete(EventKind::TurnedFaceUp {
        permanent: source,
        controller: actor,
        facts: Box::new(facts),
        spent: payment.amounts,
        spent_sources: payment.sources,
    }))
}

/// Build complete legal offers for the current priority actor.
pub fn priority_offers<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
) -> Result<Vec<Offer>, Error> {
    let player = live_player(state, *actor)?;
    let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(host, state, catalog);
    let c_frame = np_rules_actions_casting::host::CharacteristicRead::with_host(state, catalog, host);
    let c_ctx = hosts::rt_prio_to_c(context);
    let funding = funding::discover_in(&p_frame, player)?;
    let c_funding = hosts::p_groups_to_c(&funding);
    let mut offers = Vec::new();
    if let Some(source) = activation::undo_source(host, state, catalog, *actor)? {
        add_offer(&mut offers, Action::UndoMana { source }, Vec::new())?;
    }
    let additional_zones = catalog.schema_version() >= 5;
    let own_zones: &[Zone] = if additional_zones {
        &[Zone::Hand, Zone::Command, Zone::Graveyard, Zone::Exile]
    } else {
        &[Zone::Hand, Zone::Command]
    };
    let own_sources = own_zones
        .iter()
        .flat_map(|&zone| state.objects_in(*actor, zone).iter().copied());
    let granted_sources = additional_zones
        .then(|| state.play_permission_sources(*actor))
        .into_iter()
        .flatten();
    rooms::append_offers(host, state, catalog, player, hosts::rt_prio_to_p(context), &funding, &mut offers)?;
    let top_library_source = additional_zones
        .then(|| state.top_of_library(*actor))
        .flatten();
    let prepared_sources = state
        .battlefield()
        .filter(|card| card.controller == *actor && card.is_prepared())
        .map(|card| card.reference().id);
    let mut seen = BTreeSet::new();
    for id in own_sources
        .chain(granted_sources.map(|ref_| ref_.id))
        .chain(top_library_source.map(|ref_| ref_.id))
        .chain(prepared_sources)
    {
        if additional_zones && !seen.insert(id) {
            continue;
        }
        let card = state
            .card(id)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Casting-zone object is missing"))?;
        let source = card.reference();
        if state.synthetic_token_form(source).is_some() {
            continue;
        }
        let printed = definition(catalog, card)?;
        exile_for_later::add_offers(
            host, state, catalog, player, c_ctx, card, printed, &c_funding, &mut offers,
        )?;
        if land_entry::eligible_land_play_with_catalog(host, state, catalog, player, c_ctx, card, printed)?
            .is_some()
        {
            add_offer(&mut offers, Action::PlayLand { source }, Vec::new())?;
        }
        cast_offers::append_cast_offers(
            host, state, catalog, player, c_ctx, card, printed, &c_frame, &c_funding, None,
            &mut offers,
        )?;
    }
    // Only explicit public activations may be offered on another player's permanent.
    if catalog.schema_version() >= 6 {
        for card in state.battlefield().filter(|card| {
            card.controller != *actor
                && !card.face_down
                && !card.phased_out
                && state.synthetic_token_form(card.reference()).is_none()
        }) {
            for ability in &definition(catalog, card)?.abilities {
                if matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldAnyPlayer)
                    && let Some(choices) = activation::offer_choices(
                        host, &c_frame, player, c_ctx, card, ability, &c_funding,
                    )?
                {
                    add_offer(
                        &mut offers,
                        Action::Activate {
                            source: card.reference(),
                            ability: ability.id.clone(),
                        },
                        choices,
                    )?;
                }
            }
        }
    }
    for &id in state
        .objects_in(*actor, Zone::Battlefield)
        .iter()
        .chain(if catalog.schema_version() >= 4 {
            state.objects_in(*actor, Zone::Hand)
        } else {
            &[]
        })
        .chain(if additional_zones {
            state.objects_in(*actor, Zone::Graveyard)
        } else {
            &[]
        })
        .chain(if catalog.schema_version() >= 6 {
            state.objects_in(*actor, Zone::Exile)
        } else {
            &[]
        })
    {
        let card = state.card(id).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Activation source object is missing",
            )
        })?;
        let synthetic = state.synthetic_token_form(card.reference()).is_some();
        let hidden_battlefield = card.face_down && card.zone == Zone::Battlefield;
        if hidden_battlefield && !synthetic {
            let source = card.reference();
            if let Some(window) =
                face_up_special_action_payment(host, state, catalog, player, source, &funding)?
            {
                add_offer(&mut offers, Action::TurnFaceUp { source }, window.slots()?)?;
            }
        }
        let printed = if synthetic || hidden_battlefield {
            LiveAbilityPrograms::single(&[])
        } else {
            definition(catalog, card)?.live_programs(card)
        };
        let synthesized = activation::synthesized_intrinsic_mana_abilities(host, &c_frame, card)?;
        let granted = host
            .0
            .effects_temporary_activation_active(state, catalog, card.reference())?;
        for ability in printed.iter().chain(synthesized.iter()).chain(granted) {
            if let Some(choices) = activation::offer_choices(
                host, &c_frame, player, c_ctx, card, ability, &c_funding,
            )? {
                add_offer(
                    &mut offers,
                    Action::Activate {
                        source: card.reference(),
                        ability: ability.id.clone(),
                    },
                    choices,
                )?;
            }
        }
    }
    Ok(offers)
}

pub(crate) fn play_land<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
    let c_ctx = hosts::rt_prio_to_c(context);
    let (announcement, progress) =
        land_entry::prepare_land_play(host, state, catalog, actor, c_ctx, source)?;
    match hosts::c_progress_to_rt(progress)? {
        ZoneProgress::Complete(ready) => Ok(ActionOutcome::complete(land_entry::commit_land_play(
            host,
            state,
            catalog,
            c_ctx,
            announcement,
            hosts::rt_draft_to_c(ready),
        )?)),
        ZoneProgress::Awaiting(continuation) => Ok(ActionOutcome {
            stack: None,
            provisional_cast: None,
            events: Vec::new(),
            paid_cost: None,
            pending_land: Some(PendingLandPlay {
                announcement,
                continuation,
            }),
            note: None,
            wards: Vec::new(),
        }),
    }
}

pub(crate) fn c_outcome_to_typed<C: ActionsHostCallbacks>(
    o: np_rules_actions_casting::host::ActionOutcome,
) -> ActionOutcome<C::ProvisionalCast> {
    let provisional_cast = o.provisional_cast.and_then(|p| {
        p.raw
            .and_then(|raw| std::sync::Arc::downcast::<C::ProvisionalCast>(raw).ok())
            .and_then(|arc| std::sync::Arc::try_unwrap(arc).ok())
    });
    ActionOutcome {
        stack: o.stack,
        provisional_cast,
        events: o.events,
        paid_cost: o.paid_cost,
        pending_land: o.pending_land,
        note: o.note,
        wards: o
            .wards
            .into_iter()
            .map(|w| PreparedWard {
                source: w.source,
                controller: w.controller,
                card: w.card,
                cost: w.cost,
            })
            .collect(),
    }
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn cast<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    ability: &str,
    offer: &Offer,
    selection: &Selection,
    child: Option<&ChildQuote>,
) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Spell source is stale"))?;
    let origin = card.zone;
    let note = submitted_stack_note(&host.0, state, actor, selection)?;
    if state.synthetic_token_form(card.reference()).is_some() {
        return Err(reject("Synthetic tokens cannot be cast"));
    }
    let definition = definition(catalog, card)?;
    let p_ctx = hosts::rt_prio_to_p(context);
    let child_mana = child.map(|q| host.0.scheduler_child_mana(q));
    let quote = if child.is_some() {
        cast_costs::quotes_for_window(host, state, catalog, player, p_ctx, card, definition, &[], child_mana)?
            .into_iter()
            .find(|q| q.ability.id == ability)
    } else {
        cast_costs::offered_quote(host, state, catalog, player, p_ctx, card, ability, offer)?
    }
    .ok_or_else(|| reject("The selected spell cannot be cast in this window"))?;
    let fixed_alternate_payment = fixed_alternate::quote_payment(
        definition,
        &hosts::p_cast_quote_to_c(quote.clone(), definition),
    );
    if let Some(cost) = quote.ability.costs.as_ref()
        && fixed_alternate_payment.is_none()
        && let Some(reason) = spell_cost_blocker_for_method(
            host,
            cost,
            quote.path.prepared_hybrid(),
            quote.printed_symbol.is_some(),
            quote.path.method,
        )?
    {
        return Err(reject(reason));
    }
    object_payment::ensure_random_discard_available(state, actor, source, quote.ability.costs.as_ref())?;
    let preview = (quote.path.prepared()
        && (!quote.ability.targets.is_empty() || !quote.ability.target_groups.is_empty()))
    .then(|| prepared_cast::target_preview(host, state, catalog, actor, source))
    .transpose()?;
    let (target_state, target_source) = preview
        .as_ref()
        .map_or((&*state, source), |(preview, copy)| (preview, *copy));
    let target_context = TargetContext::announcing(actor, target_source);
    let terms = declaration::Terms::read(quote.ability.costs.as_ref(), selection, true)?;
    declaration::validate_x_limit(state, quote.ability.costs.as_ref(), terms.announced_x)?;
    let mut t_frame = np_rules_actions_targets::host::CharacteristicRead::new(
        target_state,
        catalog,
        host,
    );
    if quote.path.method == CastMethod::Bestow {
        t_frame = t_frame.with_bestow_announcement(true);
    }
    let (modes, host_targets, group) = modal_targets::declare_ability_targets_with_entwine(
        target_state,
        catalog,
        &t_frame,
        target_context,
        quote.ability.as_ref(),
        terms.addon.as_slice(),
        terms.entwine_paid,
        selection,
    )?;
    let p_state_frame = np_rules_actions_payment::layers::CharacteristicRead::new(host, state, catalog);
    let splice_plan = splice::declare_splice(
        &p_state_frame,
        actor,
        source,
        definition,
        quote.path.face,
        selection,
        true,
    )?;
    let mut targets = host_targets.clone();
    targets.extend(splice_plan.extra_targets.iter().cloned());
    let quote = if targets.is_empty() {
        quote
    } else {
        let route = quote.path.offered_route();
        cast_costs::quotes_for_window(
            host, state, catalog, player, p_ctx, card, definition, &targets, child_mana,
        )?
        .into_iter()
        .find(|candidate| {
            candidate.ability.id == ability
                && candidate.path.offered_route() == route
                && candidate.offering == quote.offering
                && candidate.harmonize == quote.harmonize
                && candidate.path.prepared_hybrid() == quote.path.prepared_hybrid()
                && candidate.printed_symbol == quote.printed_symbol
        })
        .ok_or_else(|| reject("The selected spell cannot be cast in this window"))?
    };
    let available_fuel = funding::discover(host, state, catalog, player)?;
    let fuel = harmonize_funding_for(&available_fuel, quote.harmonize);
    let buyback = declaration::read_buyback(
        buyback_price(catalog.schema_version(), definition, quote.path.face)
            .filter(|price| {
                price.for_quote(&quote)
                    && offer
                        .choices
                        .iter()
                        .any(|slot| slot.id == declaration::BUYBACK_SLOT)
            })
            .map(hosts::p_buyback_to_t),
        selection,
    )?
    .map(hosts::t_buyback_to_p);
    let priced = if let Some(buyback) = buyback {
        if buyback_object_slots(host, state, catalog, actor, source, buyback)?.is_none() {
            return Err(reject("The announced Buyback payment is unavailable"));
        }
        buyback.paid_ability(quote.ability.clone())?
    } else {
        if !choice_values(selection, &object_payment::slot_name(CostSlotId(0))).is_empty()
            && buyback_price(catalog.schema_version(), definition, quote.path.face).is_some_and(
                |price| price.for_quote(&quote) && !price.object_spec().objects.is_empty(),
            )
        {
            return Err(reject("Buyback objects require the Buyback declaration"));
        }
        quote.ability.clone()
    };
    let mut declaration = object_payment::declare_with_life_origin(
        &p_state_frame,
        actor,
        source,
        priced.costs.as_ref(),
        selection,
        hosts::t_terms_to_p(terms),
        if quote.path.method == CastMethod::GraveyardPaid {
            object_payment::LifeCostOrigin::PaidGraveyard
        } else {
            fixed_alternate_payment.map_or(
                object_payment::LifeCostOrigin::Battlefield,
                object_payment::LifeCostOrigin::FixedAlternate,
            )
        },
    )?;
    let authored_object_count = declaration.objects.len();
    let escape_plan = np_rules_actions_targets::actions::read_escape_exile_choices(
        host,
        state,
        actor,
        source,
        definition,
        quote.ability.costs.as_ref(),
        quote.path.method,
        selection,
        true,
    )?;
    if let Some(plan) = &escape_plan {
        let mut used_ids: BTreeSet<_> = declaration
            .objects
            .iter()
            .map(|choice| choice.object.id)
            .collect();
        for &(occurrence, object) in &plan.choices {
            if !used_ids.insert(object.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Escape exile payment duplicates another selected cost object",
                ));
            }
            declaration.objects.push(ObjectCostChoice {
                slot: plan.slot,
                occurrence,
                object,
            });
        }
    }
    let payment_modifiers = quote.payment_modifiers(host, state, actor);
    let modifier_plan =
        read_modifier_payments(host, state, catalog, actor, source, &payment_modifiers, selection)?;
    if has_modifier_choices(&modifier_plan) {
        let mut used_ids: BTreeSet<_> = declaration
            .objects
            .iter()
            .map(|choice| choice.object.id)
            .collect();
        for &(object, _) in &modifier_plan.convoke {
            if !used_ids.insert(object.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Convoke payment duplicates another selected cost object",
                ));
            }
        }
        for &object in &modifier_plan.delve {
            if !used_ids.insert(object.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Delve payment duplicates another selected cost object",
                ));
            }
        }
        for &object in &modifier_plan.improvise {
            if !used_ids.insert(object.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Improvise payment duplicates another selected cost object",
                ));
            }
        }
    }
    modal_targets::record_modes(&mut declaration, quote.ability.as_ref(), modes);
    if let Some(group) = group {
        declaration.target_groups = group.groups;
        declaration.damage_shares = group.shares;
    }
    declaration.gift_recipient = promised_opponent(
        actor,
        state.live_seats(),
        quote.ability.costs.as_ref(),
        choice_values(selection, GIFT_PROMISE),
    )?;
    declaration.cast_method = quote.path.method;
    declaration.play_permission = quote.path.permission();
    declaration.resolution_parent = child.map(|q| host.0.scheduler_child_parent_id(q));
    declaration.splice_paid = splice_plan.payments.clone();
    // Buyback replaces only a successful resolution's graveyard destination.
    let destination = if buyback.is_some() && quote.default_destination == Zone::Graveyard {
        Zone::Hand
    } else {
        quote.default_destination
    };
    let mut extra_mana = splice_plan.extra_mana.clone();
    extra_mana.extend(buyback.map(|price| price.mana));
    if let Some(mana) = object_payment::additional_mana(quote.ability.costs.as_ref(), selection)? {
        extra_mana.push(mana);
    }
    let fuel = reserve_modifier_objects(&fuel, &modifier_plan);
    let life = colored_life::Plan::read(host, state, catalog, actor, &quote, selection)?;
    declaration.colored_life_sources = life.authorities().to_vec();
    declaration.printed_symbol = quote.printed_symbol;
    let symbol_life = printed_symbol::life_cost(quote.printed_symbol);
    if symbol_life > 0 {
        let authored = quote.ability.costs.as_ref();
        let fixed_life = authored
            .map(CostSpec::checked_life_payment_total)
            .transpose()?
            .unwrap_or(0);
        let kicker_life = if terms.kicker_paid {
            authored.and_then(|cost| cost.kicker_life).unwrap_or(0)
        } else {
            0
        };
        let other_life = fixed_life
            .saturating_add(kicker_life)
            .saturating_add(buyback.map_or(0, |price| price.life()))
            .saturating_add(symbol_life);
        let total_life = life.check_with_other_life(host, state, catalog, actor, other_life)?;
        if !ev_domains::life::can_pay_life_with_catalog(
            state,
            catalog,
            host.0.events_domains_host(),
            actor,
            total_life,
        )? {
            return Err(reject("Combined life costs exceed available life"));
        }
    }
    let quote = quote.with_bargain_reduction(declaration.bargain_sacrifice.is_some());
    let total_price = hosts::checked_price_with_life_reductions(
        terms,
        &quote,
        &extra_mana,
        &modifier_plan.discount,
        life.reductions(),
    )?;
    let plan = spell_payment(
        state,
        player,
        catalog,
        total_price,
        quote.spend_scope.with_kicked(terms.kicker_paid),
        &fuel,
    )?
    .plan(selection)?;
    if let Some(offering) = quote.offering
        && !matches!(declaration.objects.as_slice(), [choice] if choice.object == offering.subject)
    {
        return Err(reject(
            "Offering requires the sacrifice bound to this quote",
        ));
    }
    if let Some(harmonize) = quote.harmonize
        && !matches!(declaration.objects.as_slice(), [choice] if choice.object == harmonize.subject)
    {
        return Err(reject(
            "Harmonize requires the creature bound to this quote",
        ));
    }
    let fixed_alternate_proof = if quote.path.method == CastMethod::AlternativeFixedMana
        && let Some((condition, payment)) = host.0.bound_fixed_alternate(
            definition,
            host.0
                .spell_ability(definition)
                .ok_or_else(|| reject("Missing printed spell"))?,
        )
    {
        let land = fixed_alternate::prepare_land(host, state, catalog, actor, condition)?;
        if matches!(
            condition,
            AlternativeCastCondition::ControlsBasicLandType { .. }
        ) && land.is_none()
        {
            return Err(reject(
                "Fixed alternate price is missing its controlled land type",
            ));
        }
        Some((land, payment.cost_spec().checked_life_payment_total()?))
    } else {
        None
    };
    let graveyard_life = if quote.path.method == CastMethod::GraveyardPaid {
        let (_, amount, _, _) = host
            .0
            .spell_ability(definition)
            .and_then(|spell| host.0.graveyard_payment(definition, spell))
            .ok_or_else(|| reject("Missing printed graveyard life payment"))?;
        if amount > 0
            && !ev_domains::life::can_pay_life_with_catalog(
                state,
                catalog,
                host.0.events_domains_host(),
                actor,
                amount,
            )
            .map_err(Error::from)?
        {
            return Err(reject("Insufficient life to pay the graveyard cast cost"));
        }
        amount
    } else {
        0
    };
    let flashback_life = flashback_life_payment(definition, quote.path.method);
    let flashback_life_total = if flashback_life > 0 {
        let total = expected_flashback_life_total(
            catalog,
            quote.ability.costs.as_ref(),
            &declaration,
            flashback_life,
        )?;
        if !ev_domains::life::can_pay_life_with_catalog(
            state,
            catalog,
            host.0.events_domains_host(),
            actor,
            total,
        )
        .map_err(Error::from)?
        {
            return Err(reject("Insufficient life to pay the Flashback life cost"));
        }
        Some(total)
    } else {
        None
    };

    let library_top_life_mv = (origin == Zone::Library
        && quote.path.method == CastMethod::WithoutManaCost
        && quote.path.authority == np_rules_actions_payment::host::OriginAuthority::PrintedPublicZone
        && state.has_library_top_life_play_turn(actor))
    .then(|| layers::printed_mana_value(definition));
    if let Some(mv) = library_top_life_mv
        && mv > 0
        && !ev_domains::life::can_pay_life_with_catalog(
            state,
            catalog,
            host.0.events_domains_host(),
            actor,
            mv,
        )
        .map_err(Error::from)?
    {
        return Err(reject(
            "Insufficient life to pay mana value from top of library",
        ));
    }
    let wards = resolution_payment::prepare_ward_triggers(host, state, catalog, actor, &targets)?;
    let linked_exile_cast_source = (origin == Zone::Exile && child.is_none())
        .then(|| state.linked_exile_creature_cast_source(actor, source))
        .flatten();
    state.clear_mana_reversibility(actor).map_err(Error::from)?;
    if origin == Zone::Graveyard
        && quote.path.authority == np_rules_actions_payment::host::OriginAuthority::GrantedGraveyard
        && state
            .consume_resolution_graveyard_cast(actor, source, source.id)
            .is_none()
        && definition.has_type(CardType::Creature)
    {
        let _ = state.consume_one_owned_graveyard_creature_cast(actor);
    }
    let top_life = if quote.path.method == CastMethod::LibraryTopLife {
        Some(library_top_life::authorize(
            host,
            state,
            catalog,
            actor,
            source,
            quote.path.face,
        )?)
    } else {
        None
    };
    let prepared = quote.path.prepared();
    let (spell, arrival_event, consumed) = if prepared {
        let (fixed, generic) = total_price.advice();
        let price_total = fixed
            .into_iter()
            .map(u64::from)
            .sum::<u64>()
            .checked_add(generic)
            .ok_or_else(|| reject("Prepared mana price overflow"))?;
        let (spell, event) = prepared_cast::make_stack_copy(
            host,
            state,
            catalog,
            actor,
            source,
            &quote.ability.id,
            price_total,
            quote.path.prepared_hybrid(),
            fixed,
        )?;
        (spell, event, None)
    } else {
        let movement =
            ZoneProposal::for_object(state, source, Zone::Stack, Some(actor)).map_err(Error::from)?;
        let cast_cause = if let Some(proof) = child {
            host.0
                .scheduler_child_cipher_creation_event(proof, catalog, state)?
        } else {
            top_life.as_ref().map(|authorized| authorized.event)
        };
        let progress = if let Some(cause) = cast_cause {
            ev_zones::events::zone::prepare_zone_with_options(
                host.0.events_zones_host(),
                state,
                catalog,
                vec![movement],
                ZoneOptions {
                    cause: Some(cause),
                    ..Default::default()
                },
            )?
        } else {
            ev_zones::events::zone::prepare_zone_change(
                host.0.events_zones_host(),
                state,
                catalog,
                vec![movement],
            )?
        };
        let ZoneProgress::Complete(mut ready) = progress else {
            return Err(reject("Casting cannot require a zone replacement choice"));
        };
        ready.select_cast_face(source, quote.path.face)?;
        let (arrival, consumed) = if quote.path.method == CastMethod::Disguise {
            if child.is_some()
                || quote.path.permission().is_some()
                || quote.path.face != FaceState::Front
            {
                return Err(reject(
                    "Disguise requires its own hand cast without a play grant or alternate face",
                ));
            }
            let arrival = ev_zones::events::zone::place_disguised_spell(
                host.0.events_zones_host(),
                state,
                catalog,
                movement,
            )?;
            let arrival = verify_single_zone_arrival(
                std::slice::from_ref(&arrival),
                source,
                Zone::Stack,
                "Disguise did not move one exact source",
                "Disguise source did not arrive on the stack",
            )?;
            (arrival, None)
        } else if top_life.is_some() {
            let arrivals = ev_zones::events::zone::commit_zone_change_with_demands(
                host.0.events_zones_host(),
                state,
                catalog,
                ready,
                BTreeMap::from([(source, DepartureDemand::default())]),
            )?;
            (
                verify_single_zone_arrival(
                    &arrivals,
                    source,
                    Zone::Stack,
                    "Library life cast changed its departure count",
                    "Library life cast changed its source",
                )?,
                None,
            )
        } else if let Some(proof) = child {
            if quote.path.permission().is_some() {
                return Err(reject(
                    "A resolving child cast cannot consume an unrelated play grant",
                ));
            }
            let mana = host.0.scheduler_child_mana(proof);
            if host.0.scheduler_child_permits_foreign_exile(mana) {
                ready.authorize_resolving_exile_cast(
                    host.0.events_zones_host(),
                    state,
                    catalog,
                    proof,
                )?;
            }
            let arrivals = ev_zones::events::zone::commit_zone_change_with_demands(
                host.0.events_zones_host(),
                state,
                catalog,
                ready,
                BTreeMap::from([(source, DepartureDemand::default())]),
            )?;
            let arrival = verify_single_zone_arrival(
                &arrivals,
                source,
                Zone::Stack,
                "Resolving cast changed its departure count",
                "Resolving cast changed its source",
            )?;
            host.0
                .scheduler_child_validate_arrival(proof, catalog, state, arrival.event, arrival.object)?;
            (arrival, None)
        } else if quote.path.method == CastMethod::Bestow {
            if quote.path.permission().is_some() || quote.path.face != FaceState::Front {
                return Err(reject(
                    "Bestow cannot consume a play grant or choose another face",
                ));
            }
            (
                ev_zones::events::zone::commit_bestowed_spell_to_stack(
                    host.0.events_zones_host(),
                    state,
                    catalog,
                    ready,
                    source,
                )?,
                None,
            )
        } else {
            commit_permitted_draft(
                host,
                state,
                catalog,
                actor,
                source,
                quote.path.permission(),
                ready,
                Zone::Stack,
                "Spell cast did not move one exact source",
                "Cast source did not arrive on the stack",
            )?
        };
        (arrival.object, arrival.event, consumed)
    };
    let fixed_alternate_life = fixed_alternate_proof.as_ref().map_or(0, |(_, amount)| *amount);
    if let Some((land, _)) = fixed_alternate_proof {
        ev_core::emit_caused(
            state,
            arrival_event,
            EventKind::FixedAlternateAuthorized {
                seat: actor,
                source: spell,
                land,
            },
        )?;
    }
    let granted_play = consumed.map(|permission| PaidGrantedPlay {
        permission,
        arrival: arrival_event,
    });
    let stack_object = StackObject {
        controller: actor,
        kind: StackKind::Spell,
        source: Some(spell),
        program: ProgramRef {
            card: definition.id.clone(),
            ability: Some(quote.ability.id.clone()),
        },
        targets: targets.clone(),
    };
    let (stack, provisional_cast) = if uses_native_prepayment_placement(host, state) {
        let (provisional, stack_id, placement_event) = host.0.scheduler_begin_cast_placement(
            state,
            stack_object,
            &declaration,
            destination,
            arrival_event,
            child,
        )?;
        if !targets.is_empty() && host.0.target_announcements_before_payment(state) {
            let prepared = ev_occ::occurrences::prepare_target_announcement(
                state,
                catalog,
                actor,
                spell,
                &quote.ability.id,
                &targets,
            )?;
            ev_occ::occurrences::publish_target_announcement(
                host.0.events_occurrences_host(),
                state,
                catalog,
                prepared,
                stack_id,
                placement_event,
            )?;
        }
        (None, Some(provisional))
    } else {
        (Some(stack_object), None)
    };
    if quote.path.method == CastMethod::Flashback
        && cast_costs::has_commander_flashback(definition, quote.path.face)
    {
        let (colored, generic) = total_price.advice();
        host.0
            .scheduler_emit_commander_flashback_locked(state, actor, spell, colored, generic)?;
    }
    if quote.path.method == CastMethod::Harmonize {
        let mut before_tap = quote.clone();
        let power = quote
            .harmonize
            .map_or(0, |tap| i64::from(tap.power.max(0)));
        before_tap.reduction = before_tap.reduction.saturating_sub(power);
        let generic_before_tap = hosts::checked_discounted_price_with_extra_mana(
            terms,
            &before_tap,
            &extra_mana,
            &modifier_plan.discount,
        )?
        .advice()
        .1;
        harmonize::record_price_lock(
            host,
            state,
            actor,
            spell,
            &quote.ability.id,
            quote
                .harmonize
                .map(|h| np_rules_actions_casting::harmonize::Choice {
                    subject: h.subject,
                    power: h.power,
                }),
            terms.announced_x,
            total_price.advice(),
            generic_before_tap,
        )?;
    }
    let payment = activation::commit_payment_with_receipt(
        host,
        state,
        catalog,
        actor,
        hosts::p_plan_to_c(plan),
    )?;
    let spent = payment.amounts;
    ev_core::expend::publish_spell_mana_paid(
        state,
        catalog,
        actor,
        spell,
        spent,
        |s, c, event, before, spent, seat, source| {
            ev_occ::occurrences::publish_timing_subscribers(
                host.0.events_occurrences_host(),
                s,
                c,
                event,
                &[Zone::Battlefield],
                |sub, observer| {
                    Ok(ev_core::expend::resolve_expend_timing(
                        &sub.timing,
                        observer.controller,
                        before,
                        spent,
                        seat,
                        source,
                    ))
                },
            )
        },
    )
    .map_err(Error::from)?;
    let spent_sources = if uses_native_mana_receipts(host, state) {
        payment.sources.clone()
    } else {
        Vec::new()
    };
    if has_modifier_choices(&modifier_plan) {
        let delve_slot = delve_cost_slot_id(quote.ability.costs.as_ref(), quote.path.method)?;
        let paid_modifiers = object_payment::commit_modifier_payments(
            host,
            state,
            catalog,
            actor,
            source,
            &quote.ability.id,
            &payment_modifiers,
            delve_slot,
            &modifier_plan,
        )?;
        let expected_count = modifier_plan
            .convoke
            .len()
            .saturating_add(modifier_plan.delve.len())
            .saturating_add(modifier_plan.improvise.len());
        if paid_modifiers.len() != expected_count
            || paid_modifiers.iter().any(|paid| paid.departure_event.0 == 0)
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Modifier payment commitment did not retain each exact paid event",
            ));
        }
        if !quote.static_payments.is_empty() {
            host.0.effects_static_payment_record_paid(
                state,
                actor,
                spell,
                &quote.ability.id,
                arrival_event,
                &quote.static_payments,
                quote.ability.costs.as_ref(),
                &paid_modifiers,
                &modifier_plan.convoke,
            )?;
        }
    }
    if let Some(offering) = quote.offering {
        let victim = state.object(offering.subject)?;
        if layers::current_fixed_mana_cost(host.0.layer_host(), state, catalog, victim)?
            != Some(offering.credit)
        {
            return Err(reject(
                "Offering sacrifice mana cost changed before payment",
            ));
        }
    }
    let mut objects = if let Some(plan) = &escape_plan {
        let mut paid = if authored_object_count > 0
            || quote
                .ability
                .costs
                .as_ref()
                .is_some_and(|spec| spec.random_discard > 0)
        {
            let mut authored_decl = declaration.clone();
            authored_decl.objects.truncate(authored_object_count);
            object_payment::commit(
                host,
                state,
                catalog,
                actor,
                source,
                quote.ability.as_ref(),
                &authored_decl,
                np_rules_actions_payment::events::DepartureDemand::default(),
            )?
        } else {
            Vec::new()
        };
        paid.extend(np_rules_actions_targets::actions::commit_escape_exiles(
            host,
            state,
            catalog,
            actor,
            source,
            &quote.ability.id,
            plan,
        )?);
        paid
    } else {
        object_payment::commit(
            host,
            state,
            catalog,
            actor,
            source,
            priced.as_ref(),
            &declaration,
            np_rules_actions_payment::events::DepartureDemand::default(),
        )?
    };
    let offering_payment = quote
        .offering
        .map(|offering| -> Result<_, Error> {
            let [choice] = objects.as_slice() else {
                return Err(reject("Offering lost its paid sacrifice"));
            };
            let (colored, generic) = total_price.advice();
            Ok(OfferingPayment {
                subject: offering.subject,
                departure: choice.departure_event,
                credit: offering.credit,
                colored,
                generic,
            })
        })
        .transpose()?;
    objects.sort_by_key(|paid| (paid.slot, paid.occurrence));
    if !splice_plan.payments.is_empty() {
        splice::commit_splice_costs(
            host,
            state,
            catalog,
            actor,
            source,
            &quote.ability.id,
            &splice_plan,
        )?;
    }
    if let Some(authorized) = top_life {
        library_top_life::pay(host, state, catalog, actor, authorized)?;
    }
    let life_events =
        if let Some(amount) = buyback.map(|price| price.life()).filter(|amount| *amount > 0) {
            vec![ev_domains::life::pay_life_with_event(
                state,
                catalog,
                host.0.events_domains_host(),
                actor,
                amount,
                None,
                Some(arrival_event),
            )
            .map_err(Error::from)?
            .ok_or_else(|| reject("Buyback life payment lost its committed debit"))?]
        } else if graveyard_life > 0 {
            vec![ev_domains::life::pay_life_with_event(
                state,
                catalog,
                host.0.events_domains_host(),
                actor,
                graveyard_life,
                None,
                Some(arrival_event),
            )?
            .ok_or_else(|| reject("Graveyard life payment lost its committed debit"))?]
        } else if fixed_alternate_life > 0 {
            vec![ev_domains::life::pay_life_with_event(
                state,
                catalog,
                host.0.events_domains_host(),
                actor,
                fixed_alternate_life,
                None,
                Some(arrival_event),
            )?
            .ok_or_else(|| reject("Fixed alternate life payment lost its committed debit"))?]
        } else if let Some(total) = flashback_life_total {
            vec![commit_flashback_life_payment(
                host, state, catalog, actor, spell, total,
            )?]
        } else {
            object_payment::commit_life_payments(
                host,
                state,
                catalog,
                actor,
                spell,
                quote.ability.as_ref(),
                &declaration,
                Some(arrival_event),
            )?
        };
    if let Some(symbol) = quote.printed_symbol {
        printed_symbol::commit(
            host,
            state,
            catalog,
            actor,
            spell,
            &quote.ability.id,
            arrival_event,
            symbol,
        )?;
    }
    life.commit(
        host,
        state,
        catalog,
        actor,
        spell,
        &quote.ability.id,
        arrival_event,
    )?;
    let activation_price = match life_events.as_slice() {
        [] => None,
        [event] => Some(PaidActivationPrice {
            option: PriceOptionId(0),
            life_payment: Some(*event),
        }),
        _ => {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Spell life payment emitted multiple events for one receipt slot",
            ));
        }
    };
    let kicker_paid = catalog.schema_version() >= 5 && declaration.kicker_paid;
    let warped = quote.path.method == CastMethod::Warp;
    let (announced_x, addons) = if catalog.schema_version() >= 6 {
        (declaration.announced_x, declaration.addons.clone())
    } else {
        (None, Vec::new())
    };
    let default_destination = (catalog.schema_version() >= 6).then_some(destination);
    let intrinsic_counter_prohibition = catalog.schema_version() >= 6
        && quote.path.method != CastMethod::Disguise
        && cast_paths::printed_counter_prohibition(
            definition.live_face_abilities(state.object(spell)?),
        );
    let paid_cost = if catalog.schema_version() >= 3 {
        Some(seal_paid_cost_receipt(
            host,
            actor,
            source,
            quote.ability.id.clone(),
            declaration,
            spent,
            payment.sources,
            default_destination,
            intrinsic_counter_prohibition,
            objects,
            activation_price,
            priced.costs.as_ref(),
            granted_play,
        )?)
    } else {
        None
    };
    if prepared {
        state.spend_prepared(source)?;
    }
    if let Some(commander) = quote.path.commander() {
        state
            .record_commander_cast(actor, commander)
            .map_err(Error::from)?;
    }
    if quote.path.method == CastMethod::Bestow {
        state.consume_temporary_bestow_timing(actor, definition);
    } else if quote.path.method != CastMethod::Disguise {
        state.consume_temporary_cast_timing(actor, definition);
    }
    if state.has_live_next_spell_cost_grants(actor) {
        let spell_face_down = state.object(spell).is_ok_and(|c| c.face_down);
        let used_free_cast = quote.path.method == CastMethod::WithoutManaCost
            && matches!(
                quote.path.authority,
                np_rules_actions_payment::host::OriginAuthority::GrantedFreeCast(_)
            );
        if let Some(facts) =
            layers::current_characteristics(host.0.layer_host(), state, catalog, spell)?
        {
            state.consume_next_spell_cost_grants(host.0.state_host(), actor, &facts, spell_face_down, used_free_cast);
        }
    }
    if let Some(linked_source) = linked_exile_cast_source {
        let _ = state.consume_linked_exile_creature_cast(actor, linked_source);
    }
    if let Some(mv) = library_top_life_mv
        && mv > 0
    {
        ev_domains::life::pay_life(state, actor, mv).map_err(Error::from)?;
    }
    Ok(ActionOutcome {
        stack,
        provisional_cast,
        events: vec![EventKind::SpellCast {
            seat: actor,
            source: spell,
            origin,
            ability: quote.ability.id.clone(),
            targets,
            spent,
            spent_sources,
            facts: None,
            kicker_paid,
            warped,
            evoked: quote.path.method == CastMethod::Evoke,
            offering: offering_payment,
            announced_x,
            addons,
            default_destination,
        }],
        paid_cost,
        pending_land: None,
        note,
        wards,
    })
}

/// Consume the scheduler's current, shape-checked offer under the Game transaction.
pub fn apply_priority_offer<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    selection: &Selection,
) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
    let c_ctx = hosts::rt_prio_to_c(context);
    let result = match &offer.action {
        Action::PlayLand { source } => play_land(host, state, catalog, *actor, context, *source),
        Action::ExileForLater {
            source,
            designation,
        } => exile_for_later::commit(
            host,
            state,
            catalog,
            *actor,
            c_ctx,
            *source,
            *designation,
            selection,
        )
        .map(c_outcome_to_typed::<C>),
        Action::UnlockRoom { source, door } => rooms::unlock(
            host, state, catalog, *actor, hosts::rt_prio_to_p(context), *source, *door, selection,
        )
        .map(|()| ActionOutcome {
            stack: None,
            provisional_cast: None,
            events: Vec::new(),
            paid_cost: None,
            pending_land: None,
            note: None,
            wards: Vec::new(),
        }),
        Action::TurnFaceUp { source } => {
            turn_special_action_up(host, state, catalog, *actor, *source, selection)
        }
        Action::UndoMana { source } => activation::undo(host, state, catalog, *actor, *source)
            .map(c_outcome_to_typed::<C>),
        Action::Activate { source, ability } => {
            activation::activate(host, state, catalog, *actor, c_ctx, *source, ability, selection)
                .map(c_outcome_to_typed::<C>)
        }
        Action::Cast { source, ability } => {
            cast(host, state, catalog, *actor, context, *source, ability, offer, selection, None)
        }
        _ => Err(reject(
            "The selected offer is not a native casting, land or activation action",
        )),
    };
    result.map_err(|error| {
        let (source, ability) = match &offer.action {
            Action::TurnFaceUp { source }
            | Action::PlayLand { source }
            | Action::UndoMana { source }
            | Action::ExileForLater { source, .. }
            | Action::UnlockRoom { source, .. } => (Some(*source), None),
            Action::Cast { source, ability } | Action::Activate { source, ability } => {
                (Some(*source), Some(ability.clone()))
            }
            _ => (None, None),
        };
        error.with_context(ErrorContext {
            source,
            ability,
            controller: Some(*actor),
            ..ErrorContext::default()
        })
    })
}

fn narrow_announced_mana_value_targets(
    frame: &np_rules_actions_targets::host::CharacteristicRead<'_>,
    context: TargetContext,
    ability: &np_card_program::artifacts::AbilityDefinition,
    prefix: &Selection,
    required: &mut Vec<ChoiceSlot>,
    updates: &mut Vec<np_rules_actions_targets::actions::payment::QuoteDomainUpdate>,
) -> Result<(), Error> {
    let Some(slots) = targets::quoted_x_slots(frame, context, &ability.targets, prefix)? else {
        return Ok(());
    };
    for slot in slots {
        if choice_values(prefix, &slot.id)
            .iter()
            .any(|value| !slot.options.contains(value))
        {
            return Err(reject(
                "Selected target is outside the announced mana value",
            ));
        }
        updates.push(np_rules_actions_targets::actions::payment::QuoteDomainUpdate::constrained(
            &slot,
        ));
        if let Some(old) = required.iter_mut().find(|old| old.id == slot.id) {
            *old = slot;
        }
    }
    Ok(())
}

/// Offers and their independent target/output choices are already authorized by the scheduler.
pub fn quote_payment<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    quote_payment_for_window(host, state, catalog, actor, context, offer, prefix, None)
}

pub fn quote_payment_for_window<C: ActionsHostCallbacks>(
    host: &ActionsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    prefix: &Selection,
    child: Option<ChildMana>,
) -> Result<PaymentQuote, Error> {
    let player = live_player(state, *actor)?;
    let p_ctx = hosts::rt_prio_to_p(context);
    let c_ctx = hosts::rt_prio_to_c(context);
    let mut required: Vec<_> = offer
        .choices
        .iter()
        .filter(|slot| {
            (target_index(&slot.id).is_some()
                || slot.id == activation::OUTPUT_SLOT
                || slot.id == activation::WATERBEND_SLOT
                || activation::is_storage_slot(&slot.id)
                || activation::is_crew_slot(&slot.id)
                || activation::is_saddle_slot(&slot.id)
                || object_payment::is_slot(&slot.id)
                || slot.id == declaration::X_SLOT
                || slot.id == modal_targets::MODE_SLOT)
                && choice_values(prefix, &slot.id).len() < usize::from(slot.min)
        })
        .cloned()
        .collect();
    let complete = required.is_empty();
    match &offer.action {
        Action::UnlockRoom { source, door } => rooms::quote(
            host, state, catalog, player, p_ctx, *source, *door, offer, prefix,
        ),
        Action::TurnFaceUp { source } => {
            let fuel = funding::discover(host, state, catalog, player)?;
            face_up_special_action_payment(host, state, catalog, player, *source, &fuel)?
                .ok_or_else(|| reject("This permanent cannot turn face up"))?
                .quote(prefix, &offer.choices, required, complete)
        }
        Action::Cast { source, ability } => {
            let card = state
                .object(*source)
                .map_err(|_| reject("Spell source is stale"))?;
            if state.synthetic_token_form(card.reference()).is_some() {
                return Err(reject("Synthetic tokens cannot be cast"));
            }
            let printed = definition(catalog, card)?;
            let quote = if child.is_some() {
                cast_costs::quotes_for_window(
                    host, state, catalog, player, p_ctx, card, printed, &[], child,
                )?
                .into_iter()
                .find(|quote| quote.ability.id == *ability)
            } else {
                cast_costs::offered_quote(host, state, catalog, player, p_ctx, card, ability, offer)?
            }
            .ok_or_else(|| reject("Spell is no longer available"))?;
            if let Some(cost) = quote.ability.costs.as_ref()
                && fixed_alternate::quote_payment(
                    printed,
                    &hosts::p_cast_quote_to_c(quote.clone(), printed),
                )
                .is_none()
                && let Some(reason) = spell_cost_blocker_for_method(
                    host,
                    cost,
                    quote.path.prepared_hybrid(),
                    quote.printed_symbol.is_some(),
                    quote.path.method,
                )?
            {
                return Err(reject(reason));
            }
            np_rules_actions_targets::actions::read_escape_exile_choices(
                host,
                state,
                *actor,
                *source,
                printed,
                quote.ability.costs.as_ref(),
                quote.path.method,
                prefix,
                false,
            )?;
            let terms = declaration::Terms::read(quote.ability.costs.as_ref(), prefix, false)?;
            declaration::validate_x_limit(state, quote.ability.costs.as_ref(), terms.announced_x)?;
            let preview = (quote.path.prepared()
                && (!quote.ability.targets.is_empty() || !quote.ability.target_groups.is_empty()))
            .then(|| prepared_cast::target_preview(host, state, catalog, *actor, *source))
            .transpose()?;
            let (target_state, target_source) = preview
                .as_ref()
                .map_or((state, *source), |(preview, copy)| (preview, *copy));
            let target_context = TargetContext::announcing(*actor, target_source);
            let modal = modal_targets::modal_quote_with_entwine(
                host,
                target_state,
                catalog,
                target_context,
                quote.ability.as_ref(),
                terms.entwine_paid,
                prefix,
            )?;
            let mode_ready = !modal
                .next
                .iter()
                .any(|slot| slot.id == modal_targets::MODE_SLOT);
            if !mode_ready {
                required.retain(|slot| slot.id != modal_targets::MODE_SLOT);
            }
            required.extend(modal.next);
            let mut modal_updates: Vec<np_rules_actions_targets::actions::payment::QuoteDomainUpdate> =
                modal.updates;
            let t_target_frame =
                np_rules_actions_targets::host::CharacteristicRead::new(target_state, catalog, host);
            narrow_announced_mana_value_targets(
                &t_target_frame,
                target_context,
                quote.ability.as_ref(),
                prefix,
                &mut required,
                &mut modal_updates,
            )?;
            if !mode_ready || required.iter().any(|slot| slot.id == declaration::X_SLOT) {
                return Ok(PaymentQuote {
                    updates: modal_updates.into_iter().map(hosts::t_update_to_p).collect(),
                    next: required,
                    can_finish: false,
                    price: None,
                });
            }
            if quote
                .ability
                .costs
                .as_ref()
                .is_some_and(|cost| cost.announced_x_objects)
            {
                let id = object_payment::slot_name(CostSlotId(0));
                let mut lane = offer
                    .choices
                    .iter()
                    .find(|s| s.id == id)
                    .cloned()
                    .ok_or_else(|| reject("Missing variable object price"))?;
                let count = terms
                    .announced_x
                    .and_then(|n| u16::try_from(n).ok())
                    .ok_or_else(|| reject("Missing bounded X payment"))?;
                let selected = choice_values(prefix, &id);
                if count > lane.max
                    || selected.len() > usize::from(count)
                    || selected.iter().any(|v| !lane.options.contains(v))
                    || selected
                        .iter()
                        .enumerate()
                        .any(|(i, v)| selected[..i].contains(v))
                {
                    return Err(reject("Object price is outside the announced X domain"));
                }
                lane.min = count;
                lane.max = count;
                modal_updates.push(
                    np_rules_actions_targets::actions::payment::QuoteDomainUpdate::constrained(
                        &lane,
                    ),
                );
                if selected.len() < usize::from(count) {
                    required.push(lane);
                }
            }
            let complete = required.is_empty();
            if choice_values(prefix, declaration::KICKER_SLOT).is_empty()
                && let Some(slot) = offer
                    .choices
                    .iter()
                    .find(|slot| slot.id == declaration::KICKER_SLOT)
            {
                required.push(slot.clone());
                if slot.min > 0 {
                    return Ok(PaymentQuote {
                        updates: modal_updates.into_iter().map(hosts::t_update_to_p).collect(),
                        next: required,
                        can_finish: false,
                        price: None,
                    });
                }
            }
            if choice_values(prefix, declaration::ENTWINE_SLOT).is_empty() {
                required.extend(
                    offer
                        .choices
                        .iter()
                        .filter(|slot| slot.id == declaration::ENTWINE_SLOT)
                        .cloned(),
                );
            }
            let available_fuel = funding::discover(host, state, catalog, player)?;
            let fuel = harmonize_funding_for(&available_fuel, quote.harmonize);
            let p_frame =
                np_rules_actions_payment::layers::CharacteristicRead::new(host, state, catalog);
            let mut t_frame =
                np_rules_actions_targets::host::CharacteristicRead::new(state, catalog, host);
            if quote.path.method == CastMethod::Bestow {
                t_frame = t_frame.with_bestow_announcement(true);
            }
            let modifier_plan = read_modifier_payments(
                host,
                state,
                catalog,
                *actor,
                *source,
                &quote.payment_modifiers(host, state, *actor),
                prefix,
            )?;
            let fuel = reserve_modifier_objects(&fuel, &modifier_plan);
            let target_t_frame = if preview.is_some() {
                &t_target_frame
            } else {
                &t_frame
            };
            let mut groups = grouped_targets::quote_groups(
                target_t_frame,
                target_context,
                None,
                &quote.ability.target_groups,
                terms.addon.as_slice(),
                prefix,
            )?;
            if quote
                .ability
                .costs
                .as_ref()
                .is_some_and(|cost| cost.per_target_mana.is_some())
            {
                let id = grouped_targets::target_slot(
                    np_card_program::artifacts::action_targets::TargetGroupId(0),
                );
                let authored = offer
                    .choices
                    .iter()
                    .find(|slot| slot.id == id)
                    .ok_or_else(|| reject("Per-target mana lacks an affordable target domain"))?;
                if choice_values(prefix, &id).len() > usize::from(authored.max) {
                    return Err(reject("Announced targets exceed affordable per-target mana"));
                }
                if let Some(update) = groups.updates.iter_mut().find(|update| update.slot == id)
                    && let np_rules_actions_targets::actions::payment::QuotedSlotDomain::Constrained {
                        max,
                        ..
                    } = &mut update.domain
                {
                    *max = (*max).min(authored.max);
                }
            }
            modal_updates.extend(groups.updates);
            let mut updates: Vec<QuoteDomainUpdate> =
                modal_updates.into_iter().map(hosts::t_update_to_p).collect();
            required.extend(groups.next);
            let mut complete = complete && groups.complete;
            if let Some(cost) = quote
                .ability
                .costs
                .as_ref()
                .filter(|cost| cost.kicker_object.is_some())
            {
                let id = object_payment::slot_name(CostSlotId(0));
                let values = choice_values(prefix, &id);
                if terms.kicker_paid {
                    let slot = object_payment::offer_kicker_object(&p_frame, *actor, *source, cost)?
                        .ok_or_else(|| {
                            reject("The announced Kicker object payment is unavailable")
                        })?;
                    if values.len() > usize::from(slot.max)
                        || values.iter().any(|value| !slot.options.contains(value))
                    {
                        return Err(reject("Kicker object choice is outside its payment domain"));
                    }
                    updates.push(QuoteDomainUpdate::constrained(&slot));
                    if values.len() < usize::from(slot.min) {
                        required.push(slot);
                        complete = false;
                    }
                } else if !values.is_empty() {
                    return Err(reject("Kicker objects require the Kicker declaration"));
                } else if offer.choices.iter().any(|slot| slot.id == id) {
                    updates.push(QuoteDomainUpdate::inactive(id));
                }
            }
            if let Some(addon) = quote
                .ability
                .costs
                .as_ref()
                .and_then(|cost| cost.addons.first())
            {
                let ceiling = np_rules_actions_targets::actions::addon_target_ceiling(
                    &t_frame,
                    target_context,
                    quote.ability.as_ref(),
                )?;
                let funding_refs: Vec<_> = fuel.iter().collect();
                let upper = funding::upper_pool(player.mana.map(i64::from), &funding_refs)?;
                let t_funding = np_rules_actions_targets::host::DeclarationFunding {
                    upper_generic_capacity: upper
                        .into_iter()
                        .fold(0i64, |sum, v| sum.saturating_add(v))
                        .saturating_add(quote.reduction.max(0)),
                    available_funding_ids: fuel.iter().map(|g| g.source.id).collect(),
                };
                let t_quote = hosts::p_cast_quote_to_t(&quote, &t_funding);
                let max = declaration::addon_bound(
                    host,
                    state,
                    &t_quote,
                    player,
                    catalog,
                    terms,
                    ceiling,
                )?;
                if terms
                    .addon
                    .is_some_and(|selected| selected.repetitions > max)
                {
                    return Err(reject("The announced repeatable price is unaffordable"));
                }
                let slot_choice =
                    declaration::numeric_slot(grouped_targets::addon_slot(addon.slot), max);
                updates.push(QuoteDomainUpdate {
                    slot: slot_choice.id.clone(),
                    domain: QuotedSlotDomain::Constrained {
                        min: slot_choice.min,
                        max: slot_choice.max,
                        options: slot_choice.options.clone(),
                    },
                });
                if let Some(slot) = quote
                    .ability
                    .costs
                    .as_ref()
                    .and_then(CostSpec::squad_discard_slot)
                {
                    let mut cards =
                        object_payment::squad_discard_slot(&p_frame, *actor, *source, slot)?;
                    let selected = choice_values(prefix, &cards.id);
                    let count = terms.addon.map_or(0, |declared| declared.repetitions);
                    if count > u32::from(cards.max)
                        || selected.len() > count as usize
                        || selected.iter().enumerate().any(|(i, value)| {
                            !cards.options.contains(value) || selected[..i].contains(value)
                        })
                    {
                        return Err(reject(
                            "squad discard choices differ from the declared payment count",
                        ));
                    }
                    if !cards.options.is_empty() {
                        cards.min = count as u16;
                        cards.max = count as u16;
                        updates.push(QuoteDomainUpdate {
                            slot: cards.id.clone(),
                            domain: QuotedSlotDomain::Constrained {
                                min: cards.min,
                                max: cards.max,
                                options: cards.options.clone(),
                            },
                        });
                        if selected.len() < count as usize {
                            required.push(cards);
                            complete = false;
                        }
                    }
                }
                if terms.addon.is_none() {
                    required.push(slot_choice);
                    complete = false;
                }
            }
            let splice_plan = splice::declare_splice(
                &p_frame,
                *actor,
                *source,
                printed,
                quote.path.face,
                prefix,
                false,
            )?;
            let splice_complete = splice_plan.missing_slots.is_empty();
            required.extend(splice_plan.missing_slots);
            let mut complete = complete && splice_complete;
            // Quote the same declared target set used to freeze the total cost at cast.
            let quote = if complete {
                let (_, mut targets, _) = modal_targets::declare_ability_targets_with_entwine(
                    target_state,
                    catalog,
                    target_t_frame,
                    target_context,
                    quote.ability.as_ref(),
                    terms.addon.as_slice(),
                    terms.entwine_paid,
                    prefix,
                )?;
                targets.extend(splice_plan.extra_targets.iter().cloned());
                if targets.is_empty() {
                    quote
                } else {
                    let route = quote.path.offered_route();
                    cast_costs::quotes_for_window(
                        host, state, catalog, player, p_ctx, card, printed, &targets, child,
                    )?
                    .into_iter()
                    .find(|candidate| {
                        candidate.ability.id == *ability
                            && candidate.path.offered_route() == route
                            && candidate.offering == quote.offering
                            && candidate.harmonize == quote.harmonize
                            && candidate.path.prepared_hybrid() == quote.path.prepared_hybrid()
                            && candidate.printed_symbol == quote.printed_symbol
                    })
                    .ok_or_else(|| reject("Spell is no longer available"))?
                }
            } else {
                quote
            };
            let mut extra_mana = splice_plan.extra_mana;
            if let Some(mana) = object_payment::additional_mana(quote.ability.costs.as_ref(), prefix)? {
                extra_mana.push(mana);
            }
            let buyback = buyback_price(catalog.schema_version(), printed, quote.path.face).filter(
                |price| {
                    price.for_quote(&quote)
                        && offer
                            .choices
                            .iter()
                            .any(|slot| slot.id == declaration::BUYBACK_SLOT)
                },
            );
            let life = colored_life::Plan::read(host, state, catalog, *actor, &quote, prefix)?;
            let paid_buyback =
                declaration::read_buyback(buyback.map(hosts::p_buyback_to_t), prefix)?
                    .map(hosts::t_buyback_to_p);
            if let Some(price) = paid_buyback {
                extra_mana.push(price.mana);
            } else if let Some(price) = buyback
                && choice_values(prefix, declaration::BUYBACK_SLOT).is_empty()
            {
                extra_mana.push(price.mana);
                let paid_price = hosts::checked_price_with_life_reductions(
                    terms,
                    &quote,
                    &extra_mana,
                    &modifier_plan.discount,
                    life.reductions(),
                )?;
                extra_mana.pop();
                let mut lane = declaration::buyback_slot();
                if spell_payment(state, player, catalog, paid_price, quote.spend_scope, &fuel)?
                    .payable()
                {
                    required.push(lane.clone());
                } else {
                    lane.options
                        .retain(|choice| !matches!(choice, ChoiceValue::Option { id } if id == "pay"));
                }
                updates.push(QuoteDomainUpdate::constrained(&lane));
            }
            if let Some(price) = buyback {
                let slots = buyback_object_slots(host, state, catalog, *actor, *source, price)?;
                if paid_buyback.is_some() {
                    for slot in
                        slots.ok_or_else(|| reject("The announced Buyback payment is unavailable"))?
                    {
                        let values = choice_values(prefix, &slot.id);
                        if values.len() > usize::from(slot.max)
                            || values.iter().any(|value| !slot.options.contains(value))
                        {
                            return Err(reject(
                                "Buyback object choice is outside its payment domain",
                            ));
                        }
                        updates.push(QuoteDomainUpdate::constrained(&slot));
                        if values.len() < usize::from(slot.min) {
                            required.push(slot);
                            complete = false;
                        }
                    }
                } else if !price.object_spec().objects.is_empty() {
                    let slot = object_payment::slot_name(CostSlotId(0));
                    if !choice_values(prefix, &slot).is_empty() {
                        return Err(reject("Buyback objects require the Buyback declaration"));
                    }
                    updates.push(QuoteDomainUpdate::inactive(slot));
                }
            }
            let bargain =
                declaration::read_bargain_sacrifice(quote.ability.costs.as_ref(), prefix)?;
            let scope = quote.spend_scope.with_kicked(terms.kicker_paid);
            let quote = quote.with_bargain_reduction(bargain.is_some());
            let price = hosts::checked_price_with_life_reductions(
                terms,
                &quote,
                &extra_mana,
                &modifier_plan.discount,
                life.reductions(),
            )?;
            let window = spell_payment(state, player, catalog, price, scope, &fuel)?;
            if !window.payable()
                && let Some(slot) = offer
                    .choices
                    .iter()
                    .find(|slot| slot.id == object_payment::CONVOKE_SLOT)
            {
                let excluded = modifier_plan
                    .convoke
                    .iter()
                    .map(|(object, _)| object.id)
                    .chain(modifier_plan.improvise.iter().map(|object| object.id))
                    .collect();
                let funding_ids = fuel.iter().map(|group| group.source.id).collect();
                if can_complete_convoke(
                    state,
                    catalog,
                    player,
                    price,
                    scope,
                    &fuel,
                    slot,
                    &excluded,
                    &funding_ids,
                )? {
                    let mut next = slot.clone();
                    next.min = u16::try_from(choice_values(prefix, &slot.id).len())
                        .unwrap_or(slot.max)
                        .saturating_add(1);
                    required.push(next);
                    return Ok(PaymentQuote {
                        updates,
                        next: required,
                        can_finish: false,
                        price: None,
                    });
                }
            }
            if bargain.is_none()
                && !window.payable()
                && let Some(slot) = offer
                    .choices
                    .iter()
                    .find(|slot| slot.id == declaration::BARGAIN_SLOT)
                && quote
                    .ability
                    .costs
                    .as_ref()
                    .and_then(|cost| cost.bargain.as_ref())
                    .is_some_and(|cost| cost.generic_reduction != 0)
            {
                let discounted = quote.clone().with_bargain_reduction(true);
                let price = hosts::checked_price_with_life_reductions(
                    terms,
                    &discounted,
                    &extra_mana,
                    &modifier_plan.discount,
                    life.reductions(),
                )?;
                if spell_payment(state, player, catalog, price, scope, &fuel)?.payable() {
                    let mut next = slot.clone();
                    next.min = 1;
                    required.push(next);
                    return Ok(PaymentQuote {
                        updates,
                        next: required,
                        can_finish: false,
                        price: None,
                    });
                }
            }
            let remaining: Vec<_> = offer
                .choices
                .iter()
                .filter(|slot| {
                    colored_life::is_slot(&slot.id) && choice_values(prefix, &slot.id).is_empty()
                })
                .cloned()
                .collect();
            let symbol_life = printed_symbol::life_cost(quote.printed_symbol);
            if !quote.colored_life_sources.is_empty() || symbol_life > 0 {
                let mut other_life = quote
                    .ability
                    .costs
                    .as_ref()
                    .map(CostSpec::checked_life_payment_total)
                    .transpose()?
                    .unwrap_or(0);
                if terms.kicker_paid {
                    other_life = other_life.saturating_add(
                        quote
                            .ability
                            .costs
                            .as_ref()
                            .and_then(|spec| spec.kicker_life)
                            .unwrap_or(0),
                    );
                }
                other_life = other_life
                    .saturating_add(paid_buyback.map_or(0, |price| price.life()))
                    .saturating_add(symbol_life);
                if symbol_life > 0
                    && !ev_domains::life::can_pay_life_with_catalog(
                        state,
                        catalog,
                        host.0.events_domains_host(),
                        *actor,
                        other_life,
                    )?
                {
                    return Err(reject("Combined life costs exceed available life"));
                }
                let committed_life =
                    life.check_with_other_life(host, state, catalog, *actor, other_life)?;
                if !window.payable() && !remaining.is_empty() {
                    let raw = hosts::raw_price_with_extra_mana(terms, &quote, &extra_mana)?
                        .adjust_colors(life.reductions().map(|count| -count));
                    if colored_life::payable(
                        host,
                        state,
                        catalog,
                        *actor,
                        &life.remaining_quote(&quote),
                        raw,
                        committed_life,
                        |candidate| {
                            let Ok(candidate) = candidate.apply_discount(
                                modifier_plan.discount.generic_reduction,
                                modifier_plan.discount.colored_reduction,
                            ) else {
                                return Ok(false);
                            };
                            Ok(spell_payment(state, player, catalog, candidate, scope, &fuel)?
                                .payable())
                        },
                    )? {
                        required.extend(remaining);
                        return Ok(PaymentQuote {
                            updates,
                            next: required,
                            can_finish: false,
                            price: None,
                        });
                    }
                }
            }
            required.extend(remaining);
            let mut result = window.quote(prefix, &offer.choices, required, complete)?;
            result.updates.extend(updates);
            Ok(result)
        }
        Action::Activate { source, ability } => {
            let card = state
                .object(*source)
                .map_err(|_| reject("Activation source is stale"))?;
            if state.synthetic_token_form(card.reference()).is_some() {
                return Err(reject("Ability is no longer available"));
            }
            let entry = definition(catalog, card)?
                .live_programs(card)
                .iter()
                .find(|entry| entry.id == *ability)
                .ok_or_else(|| reject("Ability is no longer available"))?;
            let AbilityKind::Activated { activation: spec } = &entry.kind else {
                return Err(reject("Ability is no longer available"));
            };
            if !activation::available(
                host,
                state,
                catalog,
                player,
                card,
                &spec,
                &entry.id,
                Some(c_ctx),
            )? {
                return Err(reject("Ability is no longer usable"));
            }
            if matches!(spec.result, ActivationResult::Mana(_)) && !spec.cost.costs_mana() {
                return Ok(PaymentQuote {
                    updates: Vec::new(),
                    next: required,
                    can_finish: complete,
                    price: None,
                });
            }
            let mut modal = modal_targets::modal_quote(
                host,
                state,
                catalog,
                TargetContext::announcing(*actor, *source),
                entry,
                prefix,
            )?;
            let mode_ready = !modal
                .next
                .iter()
                .any(|slot| slot.id == modal_targets::MODE_SLOT);
            required.extend(modal.next);
            if !mode_ready {
                return Ok(PaymentQuote {
                    updates: modal.updates.into_iter().map(hosts::t_update_to_p).collect(),
                    next: required,
                    can_finish: false,
                    price: None,
                });
            }
            let t_frame =
                np_rules_actions_targets::host::CharacteristicRead::new(state, catalog, host);
            if entry.costs.as_ref().is_some_and(|price| price.loyalty_x)
                && !entry.target_groups.is_empty()
            {
                let groups = grouped_targets::quote_groups(
                    &t_frame,
                    TargetContext::announcing(*actor, *source),
                    None,
                    &entry.target_groups,
                    &[],
                    prefix,
                )?;
                modal.complete &= groups.complete;
                required.extend(groups.next);
                modal.updates.extend(groups.updates);
            }
            let complete = required.is_empty() && modal.complete;
            let fuel = funding::discover(host, state, catalog, player)?;
            let c_fuel = hosts::p_groups_to_c(&fuel);
            narrow_announced_mana_value_targets(
                &t_frame,
                TargetContext::announcing(*actor, *source),
                entry,
                prefix,
                &mut required,
                &mut modal.updates,
            )?;
            let mut result = activation::quote_stack_payment(
                host, state, player, catalog, card, &spec, &c_fuel, offer, prefix, required,
                complete,
            )
            .map(hosts::c_quote_to_p)?;
            result
                .updates
                .extend(modal.updates.into_iter().map(hosts::t_update_to_p));
            Ok(result)
        }
        Action::ExileForLater {
            source,
            designation,
        } => exile_for_later::quote(
            host,
            state,
            catalog,
            player,
            c_ctx,
            *source,
            *designation,
            offer,
            prefix,
        )
        .map(hosts::c_quote_to_p),
        _ => Err(reject("This action has no payment quote")),
    }
}
