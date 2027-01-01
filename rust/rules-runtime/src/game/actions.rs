//! Native priority legality and commitment for casting, land plays and activations.

pub(crate) mod activation;
mod activation_requirements;
mod cast_costs;
mod cast_offers;
mod convoke;
pub(crate) mod colored_life;
use crate::game::artifacts::CardDefinitionExt as _;
use cast_offers::append_cast_offers;
mod cast_paths;
mod fixed_alternate;
pub(crate) mod prepared_cast;
pub(crate) use cast_paths::suspend_hand_opportunity;
pub(crate) mod child_cast;
mod declaration;
pub(crate) mod disguise;
mod exile_for_later;
pub(crate) use exile_for_later::{validate_hand_special_exiles, validate_suspend_action};
mod funding;
mod grouped_targets;
mod land_entry;
mod modal_targets;
pub(crate) mod ninjutsu;
mod library_top_life;
pub(super) mod graveyard_flashback;
pub(crate) mod sneak;
pub(crate) use object_payment::sacrifice_or_mana as supported_sacrifice_or_mana;
mod object_payment;
mod offering;
mod commander_flashback;
pub(crate) mod harmonize;
mod payment;
pub(crate) mod printed_symbol;
mod resolution_payment;
mod resources;
mod rooms;
mod rules;
pub(crate) mod splice;
mod targets;

pub use super::artifacts::cost::PaidCostReceipt;
pub(crate) use activation::{
    can_ignore_ordinary_mana, creature_can_attack_or_use_tap, validate_paid_activation_price,
};
pub(crate) use cast_costs::{buyback_price, spell_default_destination};
pub use cast_paths::{OfferedCastRoute, offered_cast_route, spell_mana_spent, spell_treasure_mana_spent};
pub(crate) use cast_paths::{has_route_bound_life_price, paid_mana_counter_prohibition, sealed_counter_prohibition, validate_cast_method_receipt};
pub use declaration::offers_paid_kicker;
pub(crate) use grouped_targets::rebind_copy_groups;
pub use grouped_targets::{DeclarationSlot, bound_group, declaration_slot};
pub(crate) use grouped_targets::validate_resolution_shared_types;
pub(crate) use land_entry::{LandAnnouncement, PendingLandPlay, commit_land_play};
pub(crate) use modal_targets::{
    BoundAbilityBody, DeclaredTriggerTargets, announced_reflexive_trigger_declaration,
    announced_trigger_declaration, bound_ability_body,
    bound_mode_parts_for_entry, quote_reflexive_trigger_targets, quote_trigger_targets,
    reflexive_trigger_target_slots, validate_reflexive_stack_declaration,
    validate_stack_declaration, validate_stack_declaration_with_x,
};
pub use modal_targets::{mode_id, mode_target_index, offered_modal_branches};
pub use payment::{PaymentQuote, QuoteDomainUpdate, QuotedManaPrice, QuotedSlotDomain};
pub(crate) use resolution_payment::{
    ResolutionManaRequest, ResolutionPaymentAnswer, commit_resolution_mana, resolution_mana_quote,
    resolution_mana_slots,
};
#[allow(unused_imports)]
pub(crate) use resolution_payment::{
    WardPaymentAnswer, WardPaymentOffer, WardPaymentRequest,
    WardResolutionOutcome, open_ward_payment, quote_ward_payment, submit_ward_payment,
};
pub use rules::{ActionRuleModes, AnnouncementTiming, CastSourcePlacement, LegendarySorceryRule};
pub(crate) use targets::{matches_damage_history_before, stack_spell_mana_value};
pub use resolution_payment::WardPaymentCost;
pub(crate) use resolution_payment::{PreparedWard, prepare_ward_triggers};
pub use targets::{TargetContext, target_index, target_is_legal};
pub(crate) use targets::{announced_targets, bind_copy_announced_target, count_legal_targets, legal_target_candidates, trigger_target_slots};

use super::artifacts::activation_requirements::{PaidActivationPrice, PriceOptionId};
use super::artifacts::cast_permissions::{CastMethod, CastPermission};
use super::artifacts::cost::{
    CostDeclaration, CostSlotId, CostSpec, ObjectCost, ObjectCostChoice, PaidGrantedPlay,
    PaidObjectCost,
};
use super::artifacts::selected_cost::SelectedCost;
use super::artifacts::{AbilityKind, ActivationResult, CardDefinition, Catalog, ManaColor, TargetRequirement};
use super::events::{
    DepartureCause, DepartureDemand, EventId, EventKind, PaidDepartureKind, ZoneArrival,
    ZoneDraft, ZoneProgress, ZoneProposal, can_pay_life_with_catalog, commit_permitted_zone_change,
    commit_zone_change, move_zone, move_zones_for_cost, pay_life_with_event, prepare_zone_change,
};
use super::layers::CharacteristicRead;
use super::scheduler::{ProgramRef, ProvisionalCast, StackKind, StackObject, begin_cast_placement};
use super::state::{
    Card, ConsumedPlayPermission, ManaPool, ObjectId, ObjectRef, PlayPermissionId, Player, SeatId, State,
    Zone,
};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Offer, OfferId, Selection,
    Target,
};
use cast_costs::offered_quote;
use payment::{PaymentWindow, Price};
use resources::SpendScope;
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug)]
pub struct PriorityContext {
    pub is_active_player: bool,
    pub in_main_phase: bool,
    pub stack_is_empty: bool,
}

impl PriorityContext {
    fn sorcery_timing(self) -> bool {
        self.is_active_player && self.in_main_phase && self.stack_is_empty
    }
}

pub struct ActionOutcome {
    pub stack: Option<StackObject>,
    pub(crate) provisional_cast: Option<ProvisionalCast>,
    pub events: Vec<EventKind>,
    pub paid_cost: Option<PaidCostReceipt>,
    pub(crate) pending_land: Option<PendingLandPlay>,
    pub(crate) note: Option<StackNote>,
    pub(crate) wards: Vec<PreparedWard>,
}

/// Optional exact text authored by the authenticated player of a stack action.
#[derive(Clone, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackNote {
    pub author: SeatId,
    pub text: String,
}

const NOTE_SLOT: &str = "note";

fn stack_note_slot(state: &State) -> Option<ChoiceSlot> {
    (state.rules_profile().edition() == crate::game::rules_profile::RulesEdition::StateAuthority)
        .then(|| ChoiceSlot {
            id: NOTE_SLOT.into(),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::NonEmptyText],
        })
}

fn submitted_stack_note(
    state: &State,
    author: SeatId,
    selection: &Selection,
) -> Result<Option<StackNote>, Error> {
    match choice_values(selection, NOTE_SLOT) {
        [] => Ok(None),
        [value @ ChoiceValue::Text { text }]
            if stack_note_slot(state).is_some_and(|slot| slot.accepts(value)) =>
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

pub(in crate::game) fn uses_native_mana_receipts(state: &State) -> bool {
    state.rules_profile().edition() == super::rules_profile::RulesEdition::StateAuthority
        && super::events::has_event_time(state)
}

pub(in crate::game) fn uses_native_prepayment_placement(state: &State) -> bool {
    uses_native_mana_receipts(state)
        && state.rules_profile().action_modes().cast_source_placement()
            == CastSourcePlacement::BeforePayment
}

impl ActionOutcome {
    fn complete(event: EventKind) -> Self {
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

fn reject(message: &str) -> Error {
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

fn spell_cost_blocker(cost: &CostSpec, hybrid: Option<ManaColor>, printed_symbol: bool) -> Result<Option<&'static str>, Error> {
    spell_cost_blocker_for_method(cost, hybrid, printed_symbol, CastMethod::Printed)
}

fn spell_cost_blocker_for_method(
    cost: &CostSpec, hybrid: Option<ManaColor>, printed_symbol: bool, method: CastMethod,
) -> Result<Option<&'static str>, Error> {
    if cost.objects.iter().any(ObjectCost::has_choice)
        && object_payment::sacrifice_or_mana(cost).is_none()
    {
        return Ok(Some("Unsupported alternative spell payment"));
    }
    let fixed_life_total = cost.checked_life_payment_total()?;
    if method != CastMethod::GraveyardPaid
        && (cost.objects.iter().any(|term| matches!(term, ObjectCost::LifePayment { .. }))
            || fixed_life_total > 0)
    {
        return Ok(Some(
            "Additional life payment costs for spells are not yet wired",
        ));
    }
    if cost
        .extended_mana
        .as_ref()
        .is_some_and(|extended| !extended.is_empty())
        && !printed_symbol
        && !hybrid.is_some_and(|color| prepared_cast::hybrid_colors(Some(cost))
            .is_some_and(|admitted| admitted.contains(&color)))
    {
        return Ok(Some(
            "Extended mana symbol costs for spells are not yet wired",
        ));
    }
    Ok(None)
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
    let [arrival] = arrivals else {
        return Err(Error::new(ErrorCode::InvalidState, count_error));
    };
    if arrival.previous != source
        || arrival.destination != destination
        || arrival.object.id != source.id
        || arrival.object.incarnation != source.incarnation.checked_add(1).unwrap_or(0)
    {
        return Err(Error::new(ErrorCode::InvalidState, mismatch_error));
    }
    Ok(arrival.clone())
}

#[allow(clippy::too_many_arguments)]
fn commit_permitted_draft(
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
        let arrivals = commit_permitted_zone_change(state, catalog, ready, consumed.clone())?;
        (arrivals, Some(consumed))
    } else {
        (commit_zone_change(state, catalog, ready)?, None)
    };
    let arrival =
        verify_single_zone_arrival(&arrivals, source, destination, count_error, mismatch_error)?;
    Ok((arrival, consumed))
}

fn escape_exile_term(card_def: &CardDefinition) -> Option<SelectedCost> {
    card_def.abilities.iter().find_map(|def| match &def.kind {
        AbilityKind::CastPermission {
            permission: permission @ CastPermission::Escape { .. },
        } => permission.escape_exile_term(),
        _ => None,
    })
}

fn flashback_life_payment(card_def: &CardDefinition, method: CastMethod) -> u32 {
    if method != CastMethod::Flashback {
        return 0;
    }
    card_def
        .abilities
        .iter()
        .find_map(|def| match &def.kind {
            AbilityKind::CastPermission {
                permission: permission @ CastPermission::Flashback { .. },
            } => Some(permission.flashback_life_payment()),
            _ => None,
        })
        .unwrap_or(0)
}

fn expected_flashback_life_total(
    catalog: &Catalog,
    cost: Option<&CostSpec>,
    declaration: &CostDeclaration,
    flashback_life: u32,
) -> Result<u32, Error> {
    if flashback_life == 0 {
        return Ok(0);
    }
    if catalog.schema_version() < 6 {
        return Err(reject("Flashback life payment requires schema version 6"));
    }
    if flashback_life > i32::MAX as u32 {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Flashback life payment exceeds i32 range",
        ));
    }
    let ability_fixed_life = match cost {
        Some(spec) => {
            let fixed = spec.checked_life_payment_total()?;
            if spec
                .objects
                .iter()
                .any(|term| matches!(term, ObjectCost::LifePayment { .. }))
                || fixed > 0
            {
                return Err(reject(
                    "Fixed life payment additional costs for spells are not yet wired",
                ));
            }
            fixed
        }
        None => 0,
    };
    let announced_x_life_count = cost.map_or(0usize, |spec| {
        spec.objects
            .iter()
            .filter(|term| matches!(term, ObjectCost::AnnouncedXLife))
            .count()
    });
    let ability_x_life = if announced_x_life_count > 0 {
        let announced_x = declaration
            .announced_x
            .ok_or_else(|| reject("Announced X life payment requires the declared X value"))?;
        if announced_x > i32::MAX as u32 {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Announced X life payment exceeds i32 range",
            ));
        }
        let count = u32::try_from(announced_x_life_count).map_err(|_| {
            Error::new(
                ErrorCode::InvalidState,
                "AnnouncedXLife cost count overflow",
            )
        })?;
        announced_x.checked_mul(count).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "AnnouncedXLife life payment total overflow",
            )
        })?
    } else {
        0
    };
    let total = flashback_life
        .checked_add(ability_fixed_life)
        .and_then(|sum| sum.checked_add(ability_x_life))
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Combined Flashback life payment total overflow",
            )
        })?;
    if total > i32::MAX as u32 {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Combined Flashback life payment total exceeds i32 range",
        ));
    }
    Ok(total)
}

fn commit_flashback_life_payment(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    spell: ObjectRef,
    total: u32,
) -> Result<EventId, Error> {
    if catalog.schema_version() < 6 {
        return Err(reject("Flashback life payment requires schema version 6"));
    }
    if total == 0 || total > i32::MAX as u32 {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Flashback life payment must be a positive i32 amount",
        ));
    }
    let card = state
        .object(spell)
        .map_err(|_| reject("Life payment source is stale"))?;
    if card.zone != Zone::Stack || card.controller != actor {
        return Err(reject(
            "Flashback life payment requires the live stack object controlled by the payer",
        ));
    }
    if !can_pay_life_with_catalog(state, catalog, actor, total).map_err(Error::from)? {
        return Err(reject("Insufficient life to pay the Flashback life cost"));
    }
    pay_life_with_event(state, catalog, actor, total, None, None)
        .map_err(Error::from)?
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Positive Flashback life payment did not emit a committed event",
            )
        })
}

fn buyback_object_slots(
    frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, price: cast_costs::BuybackPrice<'_>,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if price.life() > 0
        && !can_pay_life_with_catalog(frame.state(), frame.catalog(), actor, price.life()).map_err(Error::from)?
    {
        return Ok(None);
    }
    object_payment::offer_slots(frame, actor, source, &price.object_spec())
}

fn escape_exile_slot_id(spec: Option<&CostSpec>) -> Result<CostSlotId, Error> {
    let offset = spec.map_or(0, |cost| cost.objects.len());
    let id = u16::try_from(offset).map_err(|_| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Additional object price has too many slots",
        )
    })?;
    if id == CostSlotId::SOURCE.0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Additional object price slot space exhausted",
        ));
    }
    Ok(CostSlotId(id))
}

fn escape_exile_slot_name(slot: CostSlotId) -> String {
    format!("cost_{}", slot.0)
}

fn delve_cost_slot_id(spec: Option<&CostSpec>, method: CastMethod) -> Result<CostSlotId, Error> {
    let offset = spec
        .map_or(0, |cost| cost.objects.len())
        .saturating_add(usize::from(method == CastMethod::Escape));
    let id = u16::try_from(offset).map_err(|_| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Additional object price has too many slots",
        )
    })?;
    if id == CostSlotId::SOURCE.0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Additional object price slot space exhausted",
        ));
    }
    Ok(CostSlotId(id))
}

fn max_modifier_generic_discount(slots: &[ChoiceSlot]) -> i64 {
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

fn can_complete_convoke(
    state: &State, catalog: &Catalog, player: &Player, price: Price, scope: SpendScope,
    funding: &[funding::FundingGroup], slot: &ChoiceSlot, excluded: &BTreeSet<ObjectId>,
    funding_ids: &BTreeSet<ObjectId>,
) -> Result<bool, Error> {
    Ok(convoke::affordable(price, slot, excluded, funding_ids, |price, selected| {
        let fuel: Vec<_> = funding.iter().filter(|group|
            !selected.iter().any(|object| object.id == group.source.id)).cloned().collect();
        Ok(spell_payment(state, player, catalog, price, scope, &fuel)?.payable())
    })?.is_some())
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
    let spent = plan.improvise.iter().chain(&plan.delve).copied()
        .chain(plan.convoke.iter().map(|(source, _)| *source))
        .map(|source| source.id).collect::<BTreeSet<_>>();
    std::borrow::Cow::Owned(fuel.iter().filter(|group| !spent.contains(&group.source.id)).cloned().collect())
}

fn read_modifier_payments(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    modifiers: &[crate::game::artifacts::cost::CostPaymentModifier],
    selection: &Selection,
) -> Result<object_payment::ModifierPaymentDeclaration, Error> {
    let has_any_input = selection
        .choices
        .iter()
        .any(|input| object_payment::is_modifier_slot(&input.slot) && !input.values.is_empty());
    if !has_any_input {
        return Ok(object_payment::ModifierPaymentDeclaration::default());
    }
    if frame.catalog().schema_version() < 6 {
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
    let convoke = choice_values(selection, object_payment::CONVOKE_SLOT).iter()
        .map(|choice| convoke::read_choice(choice)
            .ok_or_else(|| reject("Expected one issued creature and payment color for Convoke")))
        .collect::<Result<Vec<_>, _>>()?;
    let delve = read_objects(
        object_payment::DELVE_SLOT,
        "Expected an issued graveyard card to exile for Delve",
    )?;
    let improvise = read_objects(
        object_payment::IMPROVISE_SLOT,
        "Expected an issued artifact to tap for Improvise",
    )?;
    object_payment::declare_modifier_payments(
        frame, actor, source, modifiers, convoke, delve, improvise,
    )
}

enum EscapeSlotOffer {
    NotEscape,
    Unpayable,
    Slot(ChoiceSlot),
}

fn escape_exile_slot(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    card_def: &CardDefinition,
    spec: Option<&CostSpec>,
    method: CastMethod,
) -> Result<EscapeSlotOffer, Error> {
    if method != CastMethod::Escape {
        return Ok(EscapeSlotOffer::NotEscape);
    }
    let term = escape_exile_term(card_def).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Escape cast lacks a valid graveyard exile cost",
        )
    })?;
    term.validate_escape_exile()?;
    let slot = escape_exile_slot_id(spec)?;
    let mut options = Vec::new();
    for &id in state.objects_in(actor, Zone::Graveyard) {
        let card = state.card(id).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Escape exile candidate is missing from graveyard",
            )
        })?;
        let candidate = card.reference();
        if cast_costs::escape_candidate_is_valid(state, actor, source, candidate) {
            options.push(ChoiceValue::CostObject { object: candidate });
        }
    }
    if options.len() < usize::from(term.count) {
        return Ok(EscapeSlotOffer::Unpayable);
    }
    Ok(EscapeSlotOffer::Slot(ChoiceSlot {
        id: escape_exile_slot_name(slot),
        min: term.count,
        max: term.count,
        options,
    }))
}

struct EscapeExilePlan {
    slot: CostSlotId,
    choices: Vec<(u16, ObjectRef)>,
}

fn read_escape_exile_choices(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    card_def: &CardDefinition,
    spec: Option<&CostSpec>,
    method: CastMethod,
    selection: &Selection,
    complete: bool,
) -> Result<Option<EscapeExilePlan>, Error> {
    if method != CastMethod::Escape {
        return Ok(None);
    }
    let term = escape_exile_term(card_def).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Escape cast lacks a valid graveyard exile cost",
        )
    })?;
    term.validate_escape_exile()?;
    let slot = escape_exile_slot_id(spec)?;
    let values = choice_values(selection, &escape_exile_slot_name(slot));
    if complete && values.len() != usize::from(term.count)
        || !complete && values.len() > usize::from(term.count)
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Escape requires the exact count of other graveyard cards to exile",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut chosen = Vec::with_capacity(values.len());
    for value in values {
        let ChoiceValue::CostObject { object } = value else {
            return Err(reject("Expected an issued Escape exile object"));
        };
        if object.id == source.id {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Escape cannot exile the spell card being cast to pay its own cost",
            ));
        }
        if !seen.insert(object.id) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Escape exile payment requires distinct graveyard cards",
            ));
        }
        if !cast_costs::escape_candidate_is_valid(state, actor, source, *object) {
            return Err(reject(
                "Escape exile payment must choose known cards from the actor's own graveyard",
            ));
        }
        chosen.push(*object);
    }
    if complete {
        cast_costs::validate_escape_graveyard_cost(state, actor, source, term.count, &chosen)?;
    }
    let choices = chosen
        .into_iter()
        .enumerate()
        .map(|(occurrence, object)| (occurrence as u16, object))
        .collect();
    Ok(Some(EscapeExilePlan { slot, choices }))
}

fn commit_escape_exiles(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability_id: &str,
    plan: &EscapeExilePlan,
) -> Result<Vec<PaidObjectCost>, Error> {
    let mut proposals = Vec::with_capacity(plan.choices.len());
    for &(occurrence, object) in &plan.choices {
        if !cast_costs::escape_candidate_is_valid(state, actor, source, object) {
            return Err(reject("Escape exile card changed before payment"));
        }
        let movement = ZoneProposal::for_object(state, object, Zone::Exile, None)
            .map_err(Error::from)?;
        let cause = DepartureCause::SelectedPaidCost {
            payer: actor,
            ability: ability_id.to_owned(),
            cost_slot: plan.slot,
            occurrence,
            operation: PaidDepartureKind::Exile,
        };
        proposals.push((movement, cause, DepartureDemand::default()));
    }
    let arrivals = move_zones_for_cost(state, catalog, proposals).map_err(Error::from)?;
    if arrivals.len() != plan.choices.len() {
        return Err(reject(
            "Escape exile movement did not retain each exact cost occurrence",
        ));
    }
    let mut paid = Vec::with_capacity(arrivals.len());
    for (arrival, &(occurrence, object)) in arrivals.into_iter().zip(&plan.choices) {
        if arrival.previous != object
            || arrival.destination != Zone::Exile
            || arrival.object.id != object.id
            || arrival.object.incarnation != object.incarnation.checked_add(1).unwrap_or(0)
        {
            return Err(reject(
                "Escape exile receipt does not match the exiled graveyard card",
            ));
        }
        paid.push(PaidObjectCost {
            slot: plan.slot,
            occurrence,
            object,
            departure_event: arrival.event,
            tap_paid: false,
        });
    }
    Ok(paid)
}

#[allow(clippy::too_many_arguments)]
fn seal_paid_cost_receipt(
    payer: SeatId,
    announced_source: ObjectRef,
    ability: String,
    declaration: CostDeclaration,
    mana_spent: ManaPool,
    spent_sources: Vec<super::state::SpentManaPortion>,
    default_destination: Option<Zone>,
    intrinsic_counter_prohibition: bool,
    objects: Vec<PaidObjectCost>,
    activation_price: Option<PaidActivationPrice>,
    cost: Option<&CostSpec>,
    granted_play: Option<PaidGrantedPlay>,
) -> Result<PaidCostReceipt, Error> {
    if objects.len() != declaration.objects.len() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Paid object receipts do not match the declared cost count",
        ));
    }
    let mut departures = BTreeSet::new();
    for (paid, selected) in objects.iter().zip(&declaration.objects) {
        if paid.slot != selected.slot
            || paid.occurrence != selected.occurrence
            || paid.object != selected.object
            || paid.departure_event.0 == 0
            || !departures.insert(paid.departure_event)
            || (declaration.cast_method == CastMethod::Escape
                && (paid.tap_paid || paid.object.id == announced_source.id))
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Paid object receipt failed linkage verification",
            ));
        }
    }
    let receipt = PaidCostReceipt {
        payer,
        announced_source,
        ability,
        declaration,
        mana_spent,
        spent_sources,
        default_destination,
        intrinsic_counter_prohibition,
        objects,
        source_damage: None,
        source_payment: None,
        counter: None,
        activation_price,
        granted_play,
    };
    receipt.validate_life_payment_receipt(cost)?;
    Ok(receipt)
}

/// A special action has neither a spell nor an activated-ability spending
/// purpose. Mana payment does not use the spell price or its adjustments.
fn face_up_special_action_payment<'a>(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    source: ObjectRef,
    funding: &'a [funding::FundingGroup],
) -> Result<Option<PaymentWindow<'a>>, Error> {
    let Some(price) = state.face_up_special_action_price(catalog, player.id, source) else {
        return Ok(None);
    };
    let window = PaymentWindow::for_player(
        state, player, catalog,
        SpendScope::Context(resources::SpendContext::for_turn_face_up(
            super::layers::current_characteristics(state, catalog, source)?
                .is_some_and(|facts| facts.has_type(crate::game::artifacts::CardType::Creature)),
        )),
        Price::new(&price, 0), funding, None, false,
    )?;
    Ok(window.payable().then_some(window))
}

fn turn_special_action_up(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let funding = funding::discover(state, catalog, player)?;
    let window = face_up_special_action_payment(state, catalog, player, source, &funding)?
        .ok_or_else(|| reject("This permanent cannot turn face up"))?;
    let plan = window.plan(selection)?;
    state.clear_mana_reversibility(actor).map_err(Error::from)?;
    let payment = activation::commit_payment_with_receipt(state, catalog, actor, plan)?;
    let price = state.face_up_special_action_price(catalog, actor, source)
        .ok_or_else(|| reject("Face-down source changed during payment"))?;
    if !super::events::exact_mana_cost_payment(&payment.amounts, &price) {
        return Err(reject("Face-up payment does not cover the required mana cost"));
    }
    if state.face_down_form(source) == Some(super::state::FaceDownForm::Disguise) {
        state.turn_disguise_face_up(catalog, actor, source)?;
    } else {
        super::effects::manifest::turn_manifested_face_up(state, catalog, actor, source)
            .map_err(Error::from)?;
    }
    let facts = super::layers::current_characteristics(state, catalog, source)?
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
pub(crate) fn priority_offers(
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
) -> Result<Vec<Offer>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.offers");
    let player = live_player(state, *actor)?;
    let frame = CharacteristicRead::new(state, catalog);
    let funding = funding::discover_in(&frame, player)?;
    let mut offers = Vec::new();
    if let Some(source) = activation::undo_source(state, catalog, *actor)? {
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
    rooms::append_offers(state, catalog, player, context, &funding, &mut offers)?;
    let top_library_source = additional_zones
        .then(|| state.top_of_library(*actor))
        .flatten();
    let prepared_sources = state.battlefield().filter(|card|
        card.controller == *actor && card.is_prepared()).map(|card| card.reference().id);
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
        exile_for_later::add_offers(state, catalog, player, context, card, printed, &funding, &mut offers)?;
        if land_entry::eligible_land_play_with_catalog(
            state, catalog, player, context, card, printed,
        )?
        .is_some()
        {
            add_offer(&mut offers, Action::PlayLand { source }, Vec::new())?;
        }
        append_cast_offers(state, catalog, player, context, card, printed, &frame, &funding, None, &mut offers)?;
    }
    // Only explicit public activations may be offered on another player's permanent.
    if catalog.schema_version() >= 6 {
        for card in state.battlefield().filter(|card| card.controller != *actor
            && !card.face_down && !card.phased_out && state.synthetic_token_form(card.reference()).is_none())
        {
            for ability in &definition(catalog, card)?.abilities {
                if matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldAnyPlayer)
                    && let Some(choices) = activation::offer_choices(
                        &frame, player, context, card, ability, &funding,
                    )?
                {
                    add_offer(&mut offers, Action::Activate {
                        source: card.reference(), ability: ability.id.clone(),
                    }, choices)?;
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
            if let Some(window) = face_up_special_action_payment(state, catalog, player, source, &funding)? {
                add_offer(&mut offers, Action::TurnFaceUp { source }, window.slots()?)?;
            }
        }
        let printed = if synthetic || hidden_battlefield {
            crate::game::artifacts::LiveAbilityPrograms::single(&[])
        } else {
            definition(catalog, card)?.live_programs(card)
        };
        let synthesized = activation::synthesized_intrinsic_mana_abilities(&frame, card)?;
        let granted = crate::game::effects::temporary_activation::active(&frame, card.reference())?;
        for ability in printed.iter().chain(synthesized.iter()).chain(granted)
        {
            if let Some(choices) =
                activation::offer_choices(&frame, player, context, card, ability, &funding)?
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
    Ok(offers)
}

fn addon_target_ceiling(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &crate::game::artifacts::AbilityDefinition,
) -> Result<Option<u32>, Error> {
    if let Some(slot) = ability.costs.as_ref().and_then(CostSpec::squad_discard_slot) {
        let source = context.source.ok_or_else(|| reject("squad discard lost its spell"))?;
        let choices = object_payment::squad_discard_slot(frame, context.actor, source, slot)?;
        return Ok(Some(u32::from(choices.max)));
    }
    if let Some(addon) = ability.costs.as_ref().and_then(|cost| cost.addons.first()) {
        grouped_targets::addon_target_ceiling(frame, context, &ability.target_groups, addon.slot)
    } else {
        Ok(None)
    }
}

const GIFT_PROMISE: &str = "gift_recipient";

fn gift_options(actor: SeatId, seats: impl Iterator<Item = SeatId>) -> Vec<(SeatId, ChoiceValue)> {
    // A promise does not target the opponent and must not participate in ward.
    seats.filter(|seat| *seat != actor).map(|seat|
        (seat, ChoiceValue::Option { id: format!("opponent_{}", seat.0) })
    ).collect()
}

fn promised_opponent(
    actor: SeatId,
    seats: impl Iterator<Item = SeatId>,
    cost: Option<&CostSpec>,
    values: &[ChoiceValue],
) -> Result<Option<SeatId>, Error> {
    if values.is_empty() { return Ok(None); }
    if let [chosen] = values
        && cost.and_then(|spec| spec.gift).is_some_and(|gift|
            matches!(gift.kind, super::artifacts::cost::GiftKind::Octopus | super::artifacts::cost::GiftKind::Fish))
        && let Some((seat, _)) = gift_options(actor, seats).into_iter().find(|(_, option)| option == chosen)
    {
        return Ok(Some(seat));
    }
    Err(Error::new(ErrorCode::InvalidSelection, "Gift needs one live opponent and its authored cost"))
}

fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
    selection
        .choices
        .iter()
        .find(|entry| entry.slot == slot)
        .map_or(&[], |entry| entry.values.as_slice())
}

/// Compatibility entry point for existing non-stack target callers.
pub fn is_legal_target(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    target_is_legal(
        state,
        catalog,
        TargetContext {
            actor,
            source: None,
            source_stack: None,
        },
        requirement,
        target,
    )
}

fn play_land(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
) -> Result<ActionOutcome, Error> {
    let (announcement, progress) =
        land_entry::prepare_land_play(state, catalog, actor, context, source)?;
    match progress {
        ZoneProgress::Complete(ready) => Ok(ActionOutcome::complete(commit_land_play(
            state,
            catalog,
            context,
            announcement,
            ready,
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

fn cast(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    ability: &str,
    offer: &Offer,
    selection: &Selection,
    child: Option<&crate::game::scheduler::child_cast::ChildQuote>,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Spell source is stale"))?;
    let origin = card.zone;
    let note = submitted_stack_note(state, actor, selection)?;
    if state.synthetic_token_form(card.reference()).is_some() {
        return Err(reject("Synthetic tokens cannot be cast"));
    }
    let definition = definition(catalog, card)?;
    let quote = if child.is_some() {
        cast_costs::quotes_for_window(state, catalog, player, context, card, definition, &[], child.map(|quote| quote.mana()))?
            .into_iter().find(|q| q.ability.id == ability)
    } else {
        offered_quote(state, catalog, player, context, card, ability, offer)?
    }.ok_or_else(|| reject("The selected spell cannot be cast in this window"))?;
    let fixed_alternate_payment = fixed_alternate::quote_payment(definition, &quote);
    if let Some(cost) = quote.ability.costs.as_ref()
        && fixed_alternate_payment.is_none()
        && let Some(reason) = spell_cost_blocker_for_method(cost, quote.path.prepared_hybrid(), quote.printed_symbol.is_some(), quote.path.method)?
    {
        return Err(reject(reason));
    }
    object_payment::ensure_random_discard_available(state, actor, source, quote.ability.costs.as_ref())?;
    let preview = (quote.path.prepared() && (!quote.ability.targets.is_empty() || !quote.ability.target_groups.is_empty()))
        .then(|| prepared_cast::target_preview(state, catalog, actor, source)).transpose()?;
    let (target_state, target_source) = preview.as_ref().map_or((&*state, source), |(preview, copy)| (preview, *copy));
    let target_context = TargetContext::announcing(actor, target_source);
    let terms = declaration::Terms::read(quote.ability.costs.as_ref(), selection, true)?;
    declaration::validate_x_limit(state, quote.ability.costs.as_ref(), terms.announced_x)?;
    let mut frame = CharacteristicRead::new(target_state, catalog);
    if quote.path.method == CastMethod::Bestow {
        frame = frame.with_bestow_announcement(crate::game::layers::CastingSubject {
            source, actor, origin,
        });
    }
    let (modes, host_targets, group) = modal_targets::declare_ability_targets_with_entwine(
        target_state,
        catalog,
        &frame,
        target_context,
        quote.ability.as_ref(),
        terms.addon.as_slice(),
        terms.entwine_paid,
        selection,
    )?;
    let splice_plan = splice::declare_splice(
        &CharacteristicRead::new(state, catalog),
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
            state, catalog, player, context, card, definition, &targets, child.map(|quote| quote.mana()),
        )?
        .into_iter()
        .find(|candidate| {
            candidate.ability.id == ability && candidate.path.offered_route() == route
                && candidate.offering == quote.offering && candidate.harmonize == quote.harmonize
                && candidate.path.prepared_hybrid() == quote.path.prepared_hybrid()
                            && candidate.printed_symbol == quote.printed_symbol
        })
        .ok_or_else(|| reject("The selected spell cannot be cast in this window"))?
    };
    let available_fuel = funding::discover(state, catalog, player)?;
    let fuel = harmonize::funding(&available_fuel, quote.harmonize);
    let buyback = declaration::read_buyback(
        buyback_price(catalog.schema_version(), definition, quote.path.face)
            .filter(|price| price.for_quote(&quote) && offer.choices.iter().any(|slot| slot.id == declaration::BUYBACK_SLOT)),
        selection,
    )?;
    let priced = if let Some(buyback) = buyback {
        let frame = CharacteristicRead::new(state, catalog);
        if buyback_object_slots(&frame, actor, source, buyback)?.is_none() {
            return Err(reject("The announced Buyback payment is unavailable"));
        }
        buyback.paid_ability(quote.ability.clone())?
    } else {
        if !choice_values(selection, &object_payment::slot_name(CostSlotId(0))).is_empty()
            && buyback_price(catalog.schema_version(), definition, quote.path.face)
                .is_some_and(|price| price.for_quote(&quote) && !price.object_spec().objects.is_empty())
        {
            return Err(reject("Buyback objects require the Buyback declaration"));
        }
        quote.ability.clone()
    };
    let mut declaration = object_payment::declare_with_life_origin(
        &CharacteristicRead::new(state, catalog),
        actor,
        source,
        priced.costs.as_ref(),
        selection,
        terms,
        if quote.path.method == CastMethod::GraveyardPaid {
            object_payment::LifeCostOrigin::PaidGraveyard
        } else {
            fixed_alternate_payment.map_or(object_payment::LifeCostOrigin::Battlefield,
                object_payment::LifeCostOrigin::FixedAlternate)
        },
    )?;
    let authored_object_count = declaration.objects.len();
    let escape_plan = read_escape_exile_choices(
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
    let payment_modifiers = quote.payment_modifiers(state, actor);
    let modifier_plan = read_modifier_payments(
        &CharacteristicRead::new(state, catalog),
        actor,
        source,
        &payment_modifiers,
        selection,
    )?;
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
        actor, state.live_seats(), quote.ability.costs.as_ref(), choice_values(selection, GIFT_PROMISE),
    )?;
    declaration.cast_method = quote.path.method;
    declaration.play_permission = quote.path.permission();
    declaration.resolution_parent = child.map(|quote| quote.parent_id());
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
    let life = colored_life::Plan::read(state, catalog, actor, &quote, selection)?;
    declaration.colored_life_sources = life.authorities().to_vec();
    declaration.printed_symbol = quote.printed_symbol;
    let symbol_life = printed_symbol::life_cost(quote.printed_symbol);
    if symbol_life > 0 {
        let authored = quote.ability.costs.as_ref();
        let fixed_life = authored.map(CostSpec::checked_life_payment_total).transpose()?.unwrap_or(0);
        let kicker_life = if terms.kicker_paid { authored.and_then(|cost| cost.kicker_life).unwrap_or(0) } else { 0 };
        let other_life = fixed_life.saturating_add(kicker_life)
            .saturating_add(buyback.map_or(0, |price| price.life()))
            .saturating_add(symbol_life);
        let total_life = life.check_with_other_life(state, catalog, actor, other_life)?;
        if !can_pay_life_with_catalog(state, catalog, actor, total_life)? {
            return Err(reject("Combined life costs exceed available life"));
        }
    }
    let quote = quote.with_bargain_reduction(declaration.bargain_sacrifice.is_some());
    let total_price = terms.checked_price_with_life_reductions(
        &quote, &extra_mana, &modifier_plan.discount, life.reductions(),
    )?;
    let plan = spell_payment(
        state, player, catalog, total_price, quote.spend_scope.with_kicked(terms.kicker_paid), &fuel,
    )?.plan(selection)?;
    if let Some(offering) = quote.offering
        && !matches!(declaration.objects.as_slice(), [choice] if choice.object == offering.subject)
    {
        return Err(reject("Offering requires the sacrifice bound to this quote"));
    }
    if let Some(harmonize) = quote.harmonize
        && !matches!(declaration.objects.as_slice(), [choice] if choice.object == harmonize.subject)
    {
        return Err(reject("Harmonize requires the creature bound to this quote"));
    }
    let fixed_alternate_proof = if quote.path.method == CastMethod::AlternativeFixedMana
        && let Some((condition, payment)) = crate::game::artifacts::cast_permissions::bound_fixed_alternate(
            definition, definition.spell_ability().ok_or_else(|| reject("Missing printed spell"))?,
        )
    {
        let land = fixed_alternate::prepare_land(state, catalog, actor, condition)?;
        if matches!(condition, crate::game::artifacts::cast_permissions::AlternativeCastCondition::ControlsBasicLandType { .. })
            && land.is_none()
        {
            return Err(reject("Fixed alternate price is missing its controlled land type"));
        }
        Some((land, payment.cost_spec().checked_life_payment_total()?))
    } else {
        None
    };
    let graveyard_life = if quote.path.method == CastMethod::GraveyardPaid {
        let (_, amount, _, _) = definition.spell_ability().and_then(|spell|
            crate::game::artifacts::cast_permissions::graveyard_payment(definition, spell))
            .ok_or_else(|| reject("Missing printed graveyard life payment"))?;
        if amount > 0 && !can_pay_life_with_catalog(state, catalog, actor, amount).map_err(Error::from)? {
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
        if !can_pay_life_with_catalog(state, catalog, actor, total).map_err(Error::from)? {
            return Err(reject("Insufficient life to pay the Flashback life cost"));
        }
        Some(total)
    } else {
        None
    };

    let library_top_life_mv = (origin == Zone::Library
        && quote.path.method == CastMethod::WithoutManaCost
        && quote.path.authority == cast_paths::OriginAuthority::PrintedPublicZone
        && state.has_library_top_life_play_turn(actor))
    .then(|| crate::game::layers::printed_mana_value(definition));
    if let Some(mv) = library_top_life_mv
        && mv > 0
        && !can_pay_life_with_catalog(state, catalog, actor, mv).map_err(Error::from)?
    {
        return Err(reject(
            "Insufficient life to pay mana value from top of library",
        ));
    }
    let wards = prepare_ward_triggers(state, catalog, actor, &targets)?;
    let linked_exile_cast_source = (origin == Zone::Exile && child.is_none())
        .then(|| state.linked_exile_creature_cast_source(actor, source))
        .flatten();
    state.clear_mana_reversibility(actor).map_err(Error::from)?;
    if origin == Zone::Graveyard
        && quote.path.authority == cast_paths::OriginAuthority::GrantedGraveyard
        && state
            .consume_resolution_graveyard_cast(actor, source, source.id)
            .is_none()
        && definition.has_type(crate::game::artifacts::CardType::Creature)
    {
        let _ = state.consume_one_owned_graveyard_creature_cast(actor);
    }
    let top_life = if quote.path.method == CastMethod::LibraryTopLife {
        Some(library_top_life::authorize(state, catalog, actor, source, quote.path.face)?)
    } else {
        None
    };
    let prepared = quote.path.prepared();
    let (spell, arrival_event, consumed) = if prepared {
        let (fixed, generic) = total_price.advice();
        let price_total = fixed.into_iter().map(u64::from).sum::<u64>()
            .checked_add(generic).ok_or_else(|| reject("Prepared mana price overflow"))?;
        let (spell, event) = prepared_cast::make_stack_copy(
            state, catalog, actor, source, &quote.ability.id, price_total, quote.path.prepared_hybrid(), fixed,
        )?;
        (spell, event, None)
    } else {
    let movement =
        ZoneProposal::for_object(state, source, Zone::Stack, Some(actor)).map_err(Error::from)?;
    let cast_cause = if let Some(proof) = child {
        proof.cipher_creation_event(state)?
    } else {
        top_life.as_ref().map(|authorized| authorized.event)
    };
    let progress = if let Some(cause) = cast_cause {
        super::events::prepare_zone_with_options(state, catalog, vec![movement], super::events::ZoneOptions {
            cause: Some(cause), ..Default::default()
        })?
    } else {
        prepare_zone_change(state, catalog, vec![movement])?
    };
    let ZoneProgress::Complete(mut ready) = progress else {
        return Err(reject("Casting cannot require a zone replacement choice"));
    };
    ready.select_cast_face(source, quote.path.face)?;
    let (arrival, consumed) = if quote.path.method == CastMethod::Disguise {
        if child.is_some() || quote.path.permission().is_some() || quote.path.face != super::state::FaceState::Front {
            return Err(reject("Disguise requires its own hand cast without a play grant or alternate face"));
        }
        let arrival = super::events::place_disguised_spell(state, catalog, movement)?;
        let arrival = verify_single_zone_arrival(
            std::slice::from_ref(&arrival), source, Zone::Stack,
            "Disguise did not move one exact source", "Disguise source did not arrive on the stack",
        )?;
        (arrival, None)
    } else if top_life.is_some() {
        let arrivals = super::events::commit_zone_change_with_demands(
            state, catalog, ready,
            std::collections::BTreeMap::from([(source, DepartureDemand::default())]),
        )?;
        (verify_single_zone_arrival(&arrivals, source, Zone::Stack,
            "Library life cast changed its departure count", "Library life cast changed its source")?, None)
    } else if let Some(proof) = child {
        if quote.path.permission().is_some() {
            return Err(reject("A resolving child cast cannot consume an unrelated play grant"));
        }
        if proof.mana().permits_foreign_exile() {
            ready.authorize_resolving_exile_cast(state, catalog, proof)?;
        }
        let arrivals = super::events::commit_zone_change_with_demands(
            state, catalog, ready,
            std::collections::BTreeMap::from([(source, super::events::DepartureDemand::default())]),
        )?;
        let arrival = verify_single_zone_arrival(&arrivals, source, Zone::Stack,
            "Resolving cast changed its departure count", "Resolving cast changed its source")?;
        proof.validate_arrival(state, arrival.event, arrival.object)?;
        (arrival, None)
    } else if quote.path.method == CastMethod::Bestow {
        if quote.path.permission().is_some() || quote.path.face != super::state::FaceState::Front {
            return Err(reject("Bestow cannot consume a play grant or choose another face"));
        }
        (super::events::commit_bestowed_spell_to_stack(state, catalog, ready, source)?, None)
    } else {
        commit_permitted_draft(state, catalog, actor, source, quote.path.permission(), ready, Zone::Stack,
            "Spell cast did not move one exact source", "Cast source did not arrive on the stack")?
    };
        (arrival.object, arrival.event, consumed)
    };
    let fixed_alternate_life = fixed_alternate_proof.as_ref().map_or(0, |(_, amount)| *amount);
    if let Some((land, _)) = fixed_alternate_proof {
        crate::game::events::emit_caused(state, arrival_event, EventKind::FixedAlternateAuthorized {
            seat: actor, source: spell, land,
        })?;
    }
    let granted_play = consumed.map(|permission| PaidGrantedPlay { permission, arrival: arrival_event });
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
    let (stack, provisional_cast) = if uses_native_prepayment_placement(state) {
        let provisional = begin_cast_placement(
            state, stack_object, &declaration, destination, arrival_event, child,
        )?;
        if !targets.is_empty()
            && state.rules_profile().action_modes().target_announcements() == AnnouncementTiming::BeforePayment
        {
            let prepared = super::events::prepare_target_announcement(
                state, catalog, actor, spell, &quote.ability.id, &targets,
            )?;
            super::events::publish_target_announcement(
                state, catalog, prepared, provisional.id(), provisional.placement_event(),
            )?;
        }
        (None, Some(provisional))
    } else {
        (Some(stack_object), None)
    };
    if quote.path.method == CastMethod::Flashback && cast_costs::has_commander_flashback(definition, quote.path.face) {
        let (colored,generic) = total_price.advice();
        super::events::emit(state, EventKind::Scheduler(super::scheduler::SchedulerEvent::CommanderFlashbackLocked {
            seat: actor, spell, colored, generic,
        }))?;
    }
    if quote.path.method == CastMethod::Harmonize {
        let mut before_tap = quote.clone();
        let power = quote.harmonize.map_or(0, |tap| i64::from(tap.power.max(0)));
        before_tap.reduction = before_tap.reduction.saturating_sub(power);
        let generic_before_tap = terms.checked_discounted_price_with_extra_mana(
            &before_tap, &extra_mana, &modifier_plan.discount,
        )?.advice().1;
        harmonize::record_price_lock(
            state, actor, spell, &quote.ability.id, quote.harmonize, terms.announced_x,
            total_price.advice(), generic_before_tap,
        )?;
    }
    let payment = activation::commit_payment_with_receipt(state, catalog, actor, plan)?;
    let spent = payment.amounts;
    super::events::publish_spell_mana_paid(state, catalog, actor, spell, spent)
        .map_err(Error::from)?;
    let spent_sources = if uses_native_mana_receipts(state) {
        payment.sources.clone()
    } else {
        Vec::new()
    };
    if has_modifier_choices(&modifier_plan) {
        let delve_slot = delve_cost_slot_id(quote.ability.costs.as_ref(), quote.path.method)?;
        let paid_modifiers = object_payment::commit_modifier_payments(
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
            crate::game::effects::static_payment::record_paid(
                state, actor, spell, &quote.ability.id, arrival_event,
                &quote.static_payments, quote.ability.costs.as_ref(), &paid_modifiers, &modifier_plan.convoke,
            )?;
        }
    }
    if let Some(offering) = quote.offering {
        let victim = state.object(offering.subject)?;
        if crate::game::layers::current_fixed_mana_cost(state, catalog, victim)? != Some(offering.credit) {
            return Err(reject("Offering sacrifice mana cost changed before payment"));
        }
    }
    let mut objects = if let Some(plan) = &escape_plan {
        let mut paid = if authored_object_count > 0
            || quote.ability.costs.as_ref().is_some_and(|spec| spec.random_discard > 0)
        {
            let mut authored_decl = declaration.clone();
            authored_decl.objects.truncate(authored_object_count);
            object_payment::commit(
                state,
                catalog,
                actor,
                source,
                quote.ability.as_ref(),
                &authored_decl,
                DepartureDemand::default(),
            )?
        } else {
            Vec::new()
        };
        paid.extend(commit_escape_exiles(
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
            state,
            catalog,
            actor,
            source,
            priced.as_ref(),
            &declaration,
            DepartureDemand::default(),
        )?
    };
    let offering_payment = quote.offering.map(|offering| -> Result<_, Error> {
        let [choice] = objects.as_slice() else {
            return Err(reject("Offering lost its paid sacrifice"));
        };
        let (colored, generic) = total_price.advice();
        Ok(crate::game::events::OfferingPayment {
            subject: offering.subject, departure: choice.departure_event,
            credit: offering.credit, colored, generic,
        })
    }).transpose()?;
    objects.sort_by_key(|paid| (paid.slot, paid.occurrence));
    if !splice_plan.payments.is_empty() {
        splice::commit_splice_costs(
            state,
            catalog,
            actor,
            source,
            &quote.ability.id,
            &splice_plan,
        )?;
    }
    if let Some(authorized) = top_life {
        library_top_life::pay(state, catalog, actor, authorized)?;
    }
    let life_events = if let Some(amount) = buyback.map(|price| price.life()).filter(|amount| *amount > 0) {
        vec![pay_life_with_event(state, catalog, actor, amount, None, Some(arrival_event)).map_err(Error::from)?
            .ok_or_else(|| reject("Buyback life payment lost its committed debit"))?]
    } else if graveyard_life > 0 {
        vec![pay_life_with_event(state, catalog, actor, graveyard_life, None, Some(arrival_event))?
            .ok_or_else(|| reject("Graveyard life payment lost its committed debit"))?]
    } else if fixed_alternate_life > 0 {
        vec![pay_life_with_event(state, catalog, actor, fixed_alternate_life, None, Some(arrival_event))?
            .ok_or_else(|| reject("Fixed alternate life payment lost its committed debit"))?]
    } else if let Some(total) = flashback_life_total {
        vec![commit_flashback_life_payment(
            state, catalog, actor, spell, total,
        )?]
    } else {
        object_payment::commit_life_payments(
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
        printed_symbol::commit(state, catalog, actor, spell, &quote.ability.id, arrival_event, symbol)?;
    }
    life.commit(state, catalog, actor, spell, &quote.ability.id, arrival_event)?;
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
            && matches!(quote.path.authority, cast_paths::OriginAuthority::GrantedFreeCast(_));
        if let Some(facts) = crate::game::layers::current_characteristics(state, catalog, spell)? {
            state.consume_next_spell_cost_grants(actor, &facts, spell_face_down, used_free_cast);
        }
    }
    if let Some(linked_source) = linked_exile_cast_source {
        let _ = state.consume_linked_exile_creature_cast(actor, linked_source);
    }
    if let Some(mv) = library_top_life_mv
        && mv > 0
    {
        crate::game::events::pay_life(state, actor, mv).map_err(Error::from)?;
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
pub(crate) fn apply_priority_offer(
    state: &mut State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let result = match &offer.action {
        Action::PlayLand { source } => play_land(state, catalog, *actor, context, *source),
        Action::ExileForLater { source, designation } => {
            exile_for_later::commit(state, catalog, *actor, context, *source, *designation, selection)
        }
        Action::UnlockRoom { source, door } =>
            rooms::unlock(state, catalog, *actor, context, *source, *door, selection),
        Action::TurnFaceUp { source } => turn_special_action_up(state, catalog, *actor, *source, selection),
        Action::UndoMana { source } => activation::undo(state, catalog, *actor, *source),
        Action::Activate { source, ability } => {
            activation::activate(state, catalog, *actor, context, *source, ability, selection)
        }
        Action::Cast { source, ability } => cast(
            state, catalog, *actor, context, *source, ability, offer, selection, None,
        ),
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
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &crate::game::artifacts::AbilityDefinition,
    prefix: &Selection,
    required: &mut Vec<ChoiceSlot>,
    updates: &mut Vec<QuoteDomainUpdate>,
) -> Result<(), Error> {
    let Some(slots) = targets::quoted_x_slots(frame, context, &ability.targets, prefix)? else {
        return Ok(());
    };
    for slot in slots {
        if choice_values(prefix, &slot.id).iter().any(|value| !slot.options.contains(value)) {
            return Err(reject("Selected target is outside the announced mana value"));
        }
        updates.push(QuoteDomainUpdate::constrained(&slot));
        if let Some(old) = required.iter_mut().find(|old| old.id == slot.id) {
            *old = slot;
        }
    }
    Ok(())
}

/// Offers and their independent target/output choices are already authorized by the scheduler.
pub(crate) fn quote_payment(
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    quote_payment_for_window(state, catalog, actor, context, offer, prefix, None)
}

pub(crate) fn quote_payment_for_window(
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    prefix: &Selection,
    child: Option<crate::game::scheduler::child_cast::ChildMana>,
) -> Result<PaymentQuote, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.quote");
    let player = live_player(state, *actor)?;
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
            state, catalog, player, context, *source, *door, offer, prefix,
        ),
        Action::TurnFaceUp { source } => {
            let fuel = funding::discover(state, catalog, player)?;
            face_up_special_action_payment(state, catalog, player, *source, &fuel)?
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
                cast_costs::quotes_for_window(state, catalog, player, context, card, printed, &[], child)?
                    .into_iter().find(|quote| quote.ability.id == *ability)
            } else {
                offered_quote(state, catalog, player, context, card, ability, offer)?
            }.ok_or_else(|| reject("Spell is no longer available"))?;
            if let Some(cost) = quote.ability.costs.as_ref()
                && fixed_alternate::quote_payment(printed, &quote).is_none()
                && let Some(reason) = spell_cost_blocker_for_method(cost, quote.path.prepared_hybrid(), quote.printed_symbol.is_some(), quote.path.method)?
            {
                return Err(reject(reason));
            }
            read_escape_exile_choices(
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
            let preview = (quote.path.prepared() && (!quote.ability.targets.is_empty() || !quote.ability.target_groups.is_empty()))
                .then(|| prepared_cast::target_preview(state, catalog, *actor, *source)).transpose()?;
            let (target_state, target_source) = preview.as_ref()
                .map_or((state, *source), |(preview, copy)| (preview, *copy));
            let target_context = TargetContext::announcing(*actor, target_source);
            let modal = modal_targets::modal_quote_with_entwine(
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
            let mut modal_updates = modal.updates;
            narrow_announced_mana_value_targets(
                &CharacteristicRead::new(target_state, catalog),
                target_context,
                quote.ability.as_ref(), prefix, &mut required, &mut modal_updates,
            )?;
            if !mode_ready || required.iter().any(|slot| slot.id == declaration::X_SLOT) {
                return Ok(PaymentQuote {
                    updates: modal_updates,
                    next: required,
                    can_finish: false,
                    price: None,
                });
            }
            if quote.ability.costs.as_ref().is_some_and(|cost| cost.announced_x_objects) {
                let id = object_payment::slot_name(CostSlotId(0));
                let mut lane = offer.choices.iter().find(|s| s.id == id).cloned()
                    .ok_or_else(|| reject("Missing variable object price"))?;
                let count = terms.announced_x.and_then(|n| u16::try_from(n).ok())
                    .ok_or_else(|| reject("Missing bounded X payment"))?;
                let selected = choice_values(prefix, &id);
                if count > lane.max || selected.len() > usize::from(count)
                    || selected.iter().any(|v| !lane.options.contains(v))
                    || selected.iter().enumerate().any(|(i, v)| selected[..i].contains(v))
                {
                    return Err(reject("Object price is outside the announced X domain"));
                }
                lane.min = count;
                lane.max = count;
                modal_updates.push(QuoteDomainUpdate::constrained(&lane));
                if selected.len() < usize::from(count) {
                    required.push(lane);
                }
            }
            let complete = required.is_empty();
            if choice_values(prefix, declaration::KICKER_SLOT).is_empty()
                && let Some(slot) = offer.choices.iter().find(|slot| slot.id == declaration::KICKER_SLOT)
            {
                required.push(slot.clone());
                if slot.min > 0 {
                    return Ok(PaymentQuote {
                        updates: modal_updates,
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
            let available_fuel = funding::discover(state, catalog, player)?;
            let fuel = harmonize::funding(&available_fuel, quote.harmonize);
            let mut frame = CharacteristicRead::new(state, catalog);
            if quote.path.method == CastMethod::Bestow {
                frame = frame.with_bestow_announcement(crate::game::layers::CastingSubject {
                    source: *source, actor: *actor, origin: card.zone,
                });
            }
            let modifier_plan = read_modifier_payments(
                &frame,
                *actor,
                *source,
                &quote.payment_modifiers(state, *actor),
                prefix,
            )?;
            let fuel = reserve_modifier_objects(&fuel, &modifier_plan);
            let prepared_frame;
            let target_frame = if preview.is_some() {
                prepared_frame = CharacteristicRead::new(target_state, catalog);
                &prepared_frame
            } else {
                &frame
            };
            let mut groups = grouped_targets::quote_groups(
                target_frame,
                target_context,
                None,
                &quote.ability.target_groups,
                terms.addon.as_slice(),
                prefix,
            )?;
            if quote.ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some()) {
                let id = grouped_targets::target_slot(crate::game::artifacts::action_targets::TargetGroupId(0));
                let authored = offer.choices.iter().find(|slot| slot.id == id)
                    .ok_or_else(|| reject("Per-target mana lacks an affordable target domain"))?;
                if choice_values(prefix, &id).len() > usize::from(authored.max) {
                    return Err(reject("Announced targets exceed affordable per-target mana"));
                }
                if let Some(update) = groups.updates.iter_mut().find(|update| update.slot == id)
                    && let QuotedSlotDomain::Constrained { max, .. } = &mut update.domain
                {
                    *max = (*max).min(authored.max);
                }
            }
            modal_updates.extend(groups.updates);
            let mut updates = modal_updates;
            required.extend(groups.next);
            let mut complete = complete && groups.complete;
            if let Some(cost) = quote.ability.costs.as_ref().filter(|cost| cost.kicker_object.is_some()) {
                let id = object_payment::slot_name(CostSlotId(0));
                let values = choice_values(prefix, &id);
                if terms.kicker_paid {
                    let slot = object_payment::offer_kicker_object(&frame, *actor, *source, cost)?
                        .ok_or_else(|| reject("The announced Kicker object payment is unavailable"))?;
                    if values.len() > usize::from(slot.max) || values.iter().any(|value| !slot.options.contains(value)) {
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
                let max = declaration::addon_bound(
                    state,
                    &quote,
                    player,
                    catalog,
                    &fuel,
                    terms,
                    addon_target_ceiling(&frame, target_context, quote.ability.as_ref())?,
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
                if let Some(slot) = quote.ability.costs.as_ref().and_then(CostSpec::squad_discard_slot) {
                    let mut cards = object_payment::squad_discard_slot(&frame, *actor, *source, slot)?;
                    let selected = choice_values(prefix, &cards.id);
                    let count = terms.addon.map_or(0, |declared| declared.repetitions);
                    if count > u32::from(cards.max) || selected.len() > count as usize
                        || selected.iter().enumerate().any(|(i, value)|
                            !cards.options.contains(value) || selected[..i].contains(value))
                    {
                        return Err(reject("squad discard choices differ from the declared payment count"));
                    }
                    if !cards.options.is_empty() {
                        cards.min = count as u16;
                        cards.max = count as u16;
                        updates.push(QuoteDomainUpdate {
                            slot: cards.id.clone(),
                            domain: QuotedSlotDomain::Constrained {
                                min:cards.min, max:cards.max, options:cards.options.clone(),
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
                &frame, *actor, *source, printed, quote.path.face, prefix, false,
            )?;
            let splice_complete = splice_plan.missing_slots.is_empty();
            required.extend(splice_plan.missing_slots);
            let mut complete = complete && splice_complete;
            // Quote the same declared target set used to freeze the total cost at cast.
            let quote = if complete {
                let (_, mut targets, _) = modal_targets::declare_ability_targets_with_entwine(
                    target_state,
                    catalog,
                    target_frame,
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
                        state, catalog, player, context, card, printed, &targets, child,
                    )?
                    .into_iter()
                    .find(|candidate| {
                        candidate.ability.id == *ability && candidate.path.offered_route() == route
                            && candidate.offering == quote.offering && candidate.harmonize == quote.harmonize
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
            let buyback = buyback_price(catalog.schema_version(), printed, quote.path.face)
                .filter(|price| price.for_quote(&quote) && offer.choices.iter().any(|slot| slot.id == declaration::BUYBACK_SLOT));
            let life = colored_life::Plan::read(state, catalog, *actor, &quote, prefix)?;
            let paid_buyback = declaration::read_buyback(buyback, prefix)?;
            if let Some(price) = paid_buyback {
                extra_mana.push(price.mana);
            } else if let Some(price) = buyback
                && choice_values(prefix, declaration::BUYBACK_SLOT).is_empty()
            {
                extra_mana.push(price.mana);
                let paid_price = terms.checked_price_with_life_reductions(
                    &quote, &extra_mana, &modifier_plan.discount, life.reductions(),
                )?;
                extra_mana.pop();
                let mut lane = declaration::buyback_slot();
                if spell_payment(state, player, catalog, paid_price, quote.spend_scope, &fuel)?.payable() {
                    required.push(lane.clone());
                } else {
                    lane.options.retain(|choice| !matches!(choice, ChoiceValue::Option { id } if id == "pay"));
                }
                updates.push(QuoteDomainUpdate::constrained(&lane));
            }
            if let Some(price) = buyback {
                let slots = buyback_object_slots(&frame, *actor, *source, price)?;
                if paid_buyback.is_some() {
                    for slot in slots.ok_or_else(|| reject("The announced Buyback payment is unavailable"))? {
                        let values = choice_values(prefix, &slot.id);
                        if values.len() > usize::from(slot.max) || values.iter().any(|value| !slot.options.contains(value)) {
                            return Err(reject("Buyback object choice is outside its payment domain"));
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
            let bargain = declaration::read_bargain_sacrifice(quote.ability.costs.as_ref(), prefix)?;
            let scope = quote.spend_scope.with_kicked(terms.kicker_paid);
            let quote = quote.with_bargain_reduction(bargain.is_some());
            let price = terms.checked_price_with_life_reductions(
                &quote, &extra_mana, &modifier_plan.discount, life.reductions(),
            )?;
            let window = spell_payment(state, player, catalog, price, scope, &fuel)?;
            if !window.payable()
                && let Some(slot) = offer.choices.iter().find(|slot| slot.id == object_payment::CONVOKE_SLOT)
            {
                let excluded = modifier_plan.convoke.iter().map(|(object, _)| object.id)
                    .chain(modifier_plan.improvise.iter().map(|object| object.id)).collect();
                let funding_ids = fuel.iter().map(|group| group.source.id).collect();
                if can_complete_convoke(state, catalog, player, price, scope, &fuel, slot,
                    &excluded, &funding_ids)?
                {
                    let mut next = slot.clone();
                    next.min = u16::try_from(choice_values(prefix, &slot.id).len())
                        .unwrap_or(slot.max).saturating_add(1);
                    required.push(next);
                    return Ok(PaymentQuote { updates, next: required, can_finish: false, price: None });
                }
            }
            if bargain.is_none() && !window.payable()
                && let Some(slot) = offer.choices.iter().find(|slot| slot.id == declaration::BARGAIN_SLOT)
                && quote.ability.costs.as_ref().and_then(|cost| cost.bargain.as_ref())
                    .is_some_and(|cost| cost.generic_reduction != 0)
            {
                let discounted = quote.clone().with_bargain_reduction(true);
                let price = terms.checked_price_with_life_reductions(
                    &discounted, &extra_mana, &modifier_plan.discount, life.reductions(),
                )?;
                if spell_payment(state, player, catalog, price, scope, &fuel)?.payable() {
                    let mut next = slot.clone();
                    next.min = 1;
                    required.push(next);
                    return Ok(PaymentQuote { updates, next: required, can_finish: false, price: None });
                }
            }
            let remaining: Vec<_> = offer.choices.iter()
                .filter(|slot| colored_life::is_slot(&slot.id) && choice_values(prefix, &slot.id).is_empty())
                .cloned().collect();
            let symbol_life = printed_symbol::life_cost(quote.printed_symbol);
            if !quote.colored_life_sources.is_empty() || symbol_life > 0 {
                let mut other_life = quote.ability.costs.as_ref()
                    .map(CostSpec::checked_life_payment_total).transpose()?.unwrap_or(0);
                if terms.kicker_paid {
                    other_life = other_life.saturating_add(
                        quote.ability.costs.as_ref().and_then(|spec| spec.kicker_life).unwrap_or(0),
                    );
                }
                other_life = other_life
                    .saturating_add(paid_buyback.map_or(0, |price| price.life()))
                    .saturating_add(symbol_life);
                if symbol_life > 0
                    && !can_pay_life_with_catalog(state, catalog, *actor, other_life)?
                {
                    return Err(reject("Combined life costs exceed available life"));
                }
                let committed_life = life.check_with_other_life(state, catalog, *actor, other_life)?;
                if !window.payable() && !remaining.is_empty() {
                    let raw = terms.raw_price_with_extra_mana(&quote, &extra_mana)?
                        .adjust_colors(life.reductions().map(|count| -count));
                    if colored_life::payable(
                        state, catalog, *actor, &life.remaining_quote(&quote), raw, committed_life,
                        |candidate| {
                            let Ok(candidate) = candidate.apply_discount(
                                modifier_plan.discount.generic_reduction, modifier_plan.discount.colored_reduction,
                            ) else {
                                return Ok(false);
                            };
                            Ok(spell_payment(state, player, catalog, candidate, scope, &fuel)?.payable())
                        },
                    )? {
                        required.extend(remaining);
                        return Ok(PaymentQuote { updates, next: required, can_finish: false, price: None });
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
            if !activation::available(state, catalog, player, card, spec, &entry.id, Some(context))?
            {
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
                    updates: modal.updates,
                    next: required,
                    can_finish: false,
                    price: None,
                });
            }
            if entry.costs.as_ref().is_some_and(|price| price.loyalty_x) && !entry.target_groups.is_empty() {
                let groups = grouped_targets::quote_groups(
                    &CharacteristicRead::new(state,catalog), TargetContext::announcing(*actor,*source),
                    None, &entry.target_groups, &[], prefix,
                )?;
                modal.complete &= groups.complete;
                required.extend(groups.next);
                modal.updates.extend(groups.updates);
            }
            let complete = required.is_empty() && modal.complete;
            let fuel = funding::discover(state, catalog, player)?;
            narrow_announced_mana_value_targets(
                &CharacteristicRead::new(state, catalog),
                TargetContext::announcing(*actor, *source),
                entry, prefix, &mut required, &mut modal.updates,
            )?;
            let mut result = activation::quote_stack_payment(
                state, player, catalog, card, spec, &fuel, offer, prefix, required, complete,
            )?;
            result.updates.extend(modal.updates);
            Ok(result)
        }
        Action::ExileForLater { source, designation } => exile_for_later::quote(
            state, catalog, player, context, *source, *designation, offer, prefix,
        ),
        _ => Err(reject("This action has no payment quote")),
    }
}

/// Indicates that policy should walk the authenticated dependent quote.
pub fn requires_declaration_quote(offer: &Offer) -> bool {
    offer.choices.iter().any(|slot| {
        matches!(
            declaration_slot(&slot.id),
            Some(
                DeclarationSlot::TargetGroup(_)
                    | DeclarationSlot::DamageShare { .. }
                    | DeclarationSlot::Addon(_)
                    | DeclarationSlot::PriceOption
            )
        ) || matches!(
            slot.id.as_str(),
            declaration::X_SLOT
                | declaration::KICKER_SLOT
                | declaration::BUYBACK_SLOT
                | declaration::ENTWINE_SLOT
                | modal_targets::MODE_SLOT
        ) || declaration::is_conspire_slot(&slot.id)
            || colored_life::is_slot(&slot.id)
            || declaration::is_bargain_slot(&slot.id)
            || declaration::is_casualty_slot(&slot.id)
            || object_payment::is_slot(&slot.id)
            || object_payment::is_modifier_slot(&slot.id)
            || activation::is_crew_slot(&slot.id)
            || activation::is_saddle_slot(&slot.id)
            || slot.id == activation::WATERBEND_SLOT
            || activation::is_storage_slot(&slot.id)
            || slot.id.starts_with("restrict_")
    }) || offer
        .choices
        .iter()
        .filter(|slot| target_index(&slot.id).is_some())
        .count()
        > 1
}

/// Existing issued selector lanes and the precise other lanes they may invalidate.
pub fn offer_quote_dependencies(offer: &Offer) -> Vec<(String, Vec<String>)> {
    let is_payment = |id: &str| {
        matches!(id, payment::PAYMENT | payment::MANA_SOURCES)
            || id.starts_with("spend_")
            || id.starts_with("reserve_")
            || id.starts_with("restrict_")
    };
    offer
        .choices
        .iter()
        .filter_map(|selector| {
            let role = declaration_slot(&selector.id);
            let affected = offer
                .choices
                .iter()
                .filter(|lane| {
                    if lane.id == selector.id {
                        return false;
                    }
                    if colored_life::is_slot(&selector.id) {
                        return colored_life::is_slot(&lane.id) || is_payment(&lane.id)
                            || matches!(lane.id.as_str(), declaration::X_SLOT | declaration::KICKER_SLOT
                                | declaration::BUYBACK_SLOT | declaration::ENTWINE_SLOT)
                            || matches!(declaration_slot(&lane.id), Some(DeclarationSlot::Addon(_)));
                    }
                    if selector.id == activation::WATERBEND_SLOT { return is_payment(&lane.id); }
                    if activation::is_storage_slot(&selector.id) {
                        return activation::is_storage_slot(&lane.id);
                    }
                    match role {
                        Some(DeclarationSlot::Mode) => {
                            modal_targets::mode_slot_parts(&lane.id).is_some()
                        }
                        Some(DeclarationSlot::TargetGroup(group)) => {
                            matches!(declaration_slot(&lane.id),
                    Some(DeclarationSlot::DamageShare{group:affected,..}) if group==affected)
                        }
                        Some(DeclarationSlot::Addon(_)) => {
                            is_payment(&lane.id)
                                || (object_payment::is_slot(&lane.id) && lane.min == 0)
                                || matches!(
                                    declaration_slot(&lane.id),
                                    Some(
                                        DeclarationSlot::X
                                            | DeclarationSlot::TargetGroup(_)
                                            | DeclarationSlot::DamageShare { .. }
                                    )
                                )
                        }
                        Some(DeclarationSlot::X) => {
                            is_payment(&lane.id)
                                || (object_payment::is_slot(&lane.id) && lane.min != lane.max)
                                || matches!(declaration_slot(&lane.id), Some(DeclarationSlot::TargetGroup(_)))
                                || target_index(&lane.id).is_some()
                                || mode_target_index(&lane.id).is_some()
                                || matches!(declaration_slot(&lane.id), Some(DeclarationSlot::TargetGroup(_)))
                                || matches!(
                                    declaration_slot(&lane.id),
                                    Some(DeclarationSlot::Addon(_))
                                )
                        }
                        Some(DeclarationSlot::PriceOption) => is_payment(&lane.id),
                        _ => {
                            if selector.id == declaration::ENTWINE_SLOT {
                                is_payment(&lane.id)
                                    || lane.id == modal_targets::MODE_SLOT
                                    || modal_targets::mode_slot_parts(&lane.id).is_some()
                            } else if matches!(selector.id.as_str(), declaration::BUYBACK_SLOT | declaration::KICKER_SLOT)
                                && object_payment::is_slot(&lane.id) && lane.min == 0
                            {
                                true
                            } else {
                                (matches!(selector.id.as_str(), declaration::KICKER_SLOT | declaration::BUYBACK_SLOT)
                                    || object_payment::is_slot(&selector.id)
                                    || object_payment::is_modifier_slot(&selector.id))
                                    && is_payment(&lane.id)
                            }
                        }
                    }
                })
                .map(|lane| lane.id.clone())
                .collect::<Vec<_>>();
            (!affected.is_empty()).then(|| (selector.id.clone(), affected))
        })
        .collect()
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ActionAdvice {
    pub is_mana: bool,
    pub tap_source: bool,
    pub sacrifice_source: bool,
    pub mana_cost: Option<(ManaPool, u64)>,
}

/// Only computed for an already-issued offer and its actor.
pub(crate) fn offer_advice(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    offer: &Offer,
) -> Result<Option<ActionAdvice>, Error> {
    let player = live_player(state, actor)?;
    match &offer.action {
        Action::TurnFaceUp { source } => Ok(state.face_up_special_action_price(catalog, actor, *source)
            .map(|cost| ActionAdvice {
                is_mana: false,
                tap_source: false,
                sacrifice_source: false,
                mana_cost: Some(Price::new(&cost, 0).advice()),
            })),
        Action::Cast { source, ability } => {
            let card = state.object(*source).map_err(Error::from)?;
            Ok(
                offered_quote(state, catalog, player, context, card, ability, offer)?.map(
                    |quote| ActionAdvice {
                        is_mana: false,
                        tap_source: false,
                        sacrifice_source: false,
                        mana_cost: Some(quote.price.advice()),
                    },
                ),
            )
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

#[cfg(test)]
mod tests;

#[cfg(test)]
mod announced_x_life_tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CardProvenance, CardType, ManaColor, ManaCost, fixture_catalog_v6,
    };
    use crate::game::events::{event_at, events_after, tail};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use crate::game::wire::ChoiceInput;

    fn deluge_state(life: i32) -> (Catalog, State, CostSpec) {
        let pin = "1".repeat(64);
        let card_id = "00000000-0000-0000-0000-000000000101";
        let spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        let card_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: card_id.into(),
            name: "Toxic Deluge Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![crate::game::artifacts::instruction::Operation::Draw {
                    amount: 1,
                }],
                costs: Some(spec.clone()),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![card_def]).expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "toxic-deluge-cast-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: card_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .expect("fixture state");
        state
            .add_mana(SeatId(0), [0, 0, 3, 0, 0, 0])
            .expect("seed mana pool");
        (catalog, state, spec)
    }

    fn main_phase_ctx() -> PriorityContext {
        PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        }
    }

    #[test]
    fn secondary_cast_seals_the_exact_face_and_restore_rejects_a_front_alias() {
        use crate::game::Game;
        use crate::game::artifacts::{CardFaceDefinition, CardLayout, Operation, fixture_ability};
        use crate::game::scheduler::stack;
        use crate::game::state::{FaceState, Snapshot};
        use crate::game::wire::{Command, Viewer};
        use std::sync::Arc;

        let (fixture_catalog, _, _) = deluge_state(20);
        let mut definition = fixture_catalog.cards().next().unwrap().clone();
        let id = definition.id.clone();
        let front = format!("{id}:spell:Dawn");
        let back = format!("{id}:spell:Dusk");
        definition.name = "Dawn".into();
        definition.layout = CardLayout::ModalDfc;
        definition.mana_cost = Some(ManaCost { generic: 0, colored: [0, 0, 1, 0, 0, 0] });
        definition.abilities = vec![fixture_ability(
            front.clone(), AbilityKind::Spell, vec![], vec![Operation::GainLife { amount: 1 }],
        )];
        definition.secondary_face = Some(CardFaceDefinition {
            face_id: "Dusk".into(),
            name: "Dusk".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            mana_cost: Some(ManaCost { generic: 0, colored: [0, 0, 2, 0, 0, 0] }),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![fixture_ability(
                back.clone(), AbilityKind::Spell, vec![], vec![Operation::GainLife { amount: 2 }],
            )],
        });
        let resolving = child_cast::resolution_spell_faces(&definition);
        assert_eq!(resolving.len(), 2);
        assert_eq!(resolving[0].0, FaceState::Front);
        assert_eq!(resolving[0].1.id, front);
        assert_eq!(resolving[0].2.unwrap().colored[2], 1);
        assert_eq!(resolving[1].0, FaceState::Back);
        assert_eq!(resolving[1].1.id, back);
        assert_eq!(resolving[1].2.unwrap().colored[2], 2);
        let catalog = Arc::new(fixture_catalog_v6(vec![definition]).unwrap());
        let caster = SeatId(0);
        let opponent = SeatId(1);
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "secondary-cast".into(),
            seed: 91,
            first_player: caster,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 20 },
                FixturePlayer { label: "B".into(), life: 20 },
            ],
            cards: vec![FixtureCard {
                definition: id.clone(), owner: caster, controller: caster,
                zone: Zone::Hand, tapped: false, commander: false,
            }],
        }).unwrap();
        game.state.add_mana(caster, [0, 0, 2, 0, 0, 0]).unwrap();
        let command = |game: &Game, actor, matches: &dyn Fn(&Action) -> bool| {
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| matches(&offer.action)).unwrap();
            Command {
                pilot: actor, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection { choices: vec![] },
            }
        };
        let cast = command(&game, caster, &|action|
            matches!(action, Action::Cast { ability, .. } if ability == &back));
        game.submit(&cast).unwrap();
        let entry = stack(game.trusted_state()).last().unwrap();
        assert_eq!(entry.object.program.ability.as_deref(), Some(back.as_str()));
        let spell = entry.object.source.unwrap();
        assert_eq!(game.trusted_state().object(spell).unwrap().face_state(), FaceState::Back);
        assert_eq!(game.trusted_state().player(caster).unwrap().mana, [0; 6]);
        let saved = game.snapshot();
        let mut forged = serde_json::to_value(&saved).unwrap();
        let cards = forged["state"]["cards"].as_object_mut().unwrap();
        let wrong_face = cards.values_mut().find(|card| card["definition"] == id).unwrap();
        wrong_face["face_state"] = serde_json::json!("front");
        let alias: Snapshot = serde_json::from_value(forged).unwrap();
        assert!(Game::restore(Arc::clone(&catalog), alias).is_err());

        let mut restored = Game::restore(Arc::clone(&catalog), saved).unwrap();
        for player in [caster, opponent] {
            let pass = command(&restored, player, &|action| *action == Action::Pass);
            restored.submit(&pass).unwrap();
        }
        assert_eq!(restored.trusted_state().player(caster).unwrap().life, 22);
        let grave = restored.trusted_state().objects_in(caster, Zone::Graveyard)[0];
        assert_eq!(restored.trusted_state().card(grave).unwrap().face_state(), FaceState::Front);
    }

    #[test]
    fn permanent_gift_requires_one_live_opponent_or_no_promise() {
        use crate::game::artifacts::cost::{GiftCostSpec, GiftKind};
        let cost = CostSpec { gift: Some(GiftCostSpec { kind: GiftKind::Octopus }), ..Default::default() };
        let actor = SeatId(0);
        let seats = || [actor, SeatId(1), SeatId(2)].into_iter();
        let choices = gift_options(actor, seats());
        assert_eq!(choices.len(), 2);
        let values: Vec<_> = choices.into_iter().map(|(_, option)| option).collect();
        assert_eq!(promised_opponent(actor, seats(), Some(&cost), &[]).unwrap(), None);
        assert_eq!(promised_opponent(actor, seats(), Some(&cost), &values[1..]).unwrap(), Some(SeatId(2)));
        assert!(promised_opponent(actor, seats(), Some(&cost), &values).is_err());
        assert!(promised_opponent(actor, seats(), None, &values[..1]).is_err());
        assert!(promised_opponent(actor, seats().take(2), Some(&cost), &values[1..]).is_err());
        assert!(promised_opponent(actor, seats(), Some(&cost),
            &[ChoiceValue::Option { id: "opponent_0".into() }]).is_err());
    }

    fn selection_with_x(x: u32) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: declaration::X_SLOT.into(),
                values: vec![ChoiceValue::Number { value: x }],
            }],
        }
    }

    #[test]
    fn spell_cost_blocker_unblocks_only_pure_announced_x_life() {
        let announced_only = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert_eq!(spell_cost_blocker(&announced_only, None, false).unwrap(), None);

        let fixed_only = CostSpec {
            objects: vec![ObjectCost::LifePayment { amount: 2 }],
            ..announced_only.clone()
        };
        assert!(spell_cost_blocker(&fixed_only, None, false).unwrap().is_some());

        let mixed = CostSpec {
            objects: vec![
                ObjectCost::LifePayment { amount: 2 },
                ObjectCost::AnnouncedXLife,
            ],
            ..announced_only
        };
        assert!(spell_cost_blocker(&mixed, None, false).unwrap().is_some());
    }

    #[test]
    fn cast_announced_x_life_pays_three_allows_zero_and_rejects_excess_atomically() {
        // Legal X = 3 pays 3 life and seals the committed event receipt.
        let (catalog, mut state, spec) = deluge_state(20);
        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .expect("AnnouncedXLife cast offer");
        let outcome = apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            main_phase_ctx(),
            offer,
            &selection_with_x(3),
        )
        .expect("cast with X = 3");
        assert!(outcome.stack.is_some() || outcome.provisional_cast.is_some());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 0, 0, 0, 0]);
        let paid = outcome.paid_cost.expect("paid cost receipt");
        assert_eq!(paid.declaration.announced_x, Some(3));
        assert!(paid.validate_for(Some(&spec)).is_ok());
        assert_eq!(paid.validate_life_payment_receipt(Some(&spec)).unwrap(), 3);
        let event_id = paid
            .activation_price
            .and_then(|price| price.life_payment)
            .expect("life payment event id");
        assert!(matches!(
            event_at(&state, event_id).map(|row| &row.kind),
            Some(EventKind::LifeChanged {
                seat: SeatId(0),
                delta: -3,
            })
        ));

        // X > life is rejected atomically with no life, mana, zone, or event mutation.
        let (catalog, mut state, _) = deluge_state(20);
        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .expect("AnnouncedXLife cast offer");
        let cursor = tail(&state);
        assert!(
            apply_priority_offer(
                &mut state,
                &catalog,
                &SeatId(0),
                main_phase_ctx(),
                offer,
                &selection_with_x(21),
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 3, 0, 0, 0]);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert!(events_after(&state, cursor).is_empty());

        // Legal X = 0 casts without paying life or emitting a life-payment event.
        let (catalog, mut state, spec) = deluge_state(20);
        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .expect("AnnouncedXLife cast offer");
        let cursor = tail(&state);
        let outcome = apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            main_phase_ctx(),
            offer,
            &selection_with_x(0),
        )
        .expect("cast with X = 0");
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        let paid = outcome.paid_cost.expect("paid cost receipt");
        assert_eq!(paid.declaration.announced_x, Some(0));
        assert!(paid.activation_price.is_none());
        assert_eq!(paid.validate_life_payment_receipt(Some(&spec)).unwrap(), 0);
        assert!(
            !events_after(&state, cursor).iter().any(|row| matches!(
                row.kind,
                EventKind::LifeChanged { .. } | EventKind::LifeLost { .. }
            ))
        );
    }
}

#[cfg(test)]
mod intrinsic_mana_offer_tests {
    use super::*;
    use crate::game::artifacts::continuous::{
        AttachedFormChange, ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
    };
    use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
    use crate::game::artifacts::activation_requirements::ActivationRequirements;
    use crate::game::artifacts::entry::BasicLandType;
    use crate::game::artifacts::object_predicate::ObjectPredicate;
    use crate::game::artifacts::{
        ActivationAccess, ActivationResult, ActivationTiming, CardProvenance, CardType, ManaCost,
        ManaOutput, fixture_ability, fixture_catalog_v6,
    };
    use crate::game::layers::Modifier;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    #[test]
    fn priority_offers_chains_synthesized_intrinsic_mana_and_activates_island() {
        let pin = "2".repeat(64);
        let prov = || CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin.clone(),
            commander_legal: true,
        };
        let wastes_id = "00000000-0000-0000-0000-000000000201";
        let stormtide_id = "00000000-0000-0000-0000-000000000202";
        let wastes_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: wastes_id.into(),
            name: "Wastes Fixture".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{wastes_id}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            source: prov(),
            saga_final_chapter: None,
        };
        let stormtide_def = CardDefinition {
            id: stormtide_id.into(),
            name: "Stormtide Fixture".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: vec!["Leviathan".into()],
            power: Some(8),
            toughness: Some(8),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{stormtide_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{stormtide_id}:static:front:n1"),
                AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        control_change: None,
                        base: ContinuousModifier {
                            recipients: RecipientBinding::Battlefield {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Land],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: Vec::new(),
                            },
                        },
                        condition: None,
                        quantity: None,
                        exclude_recipient_from_quantity: false,
                        recipient_quantity: None,
                        protection: Vec::new(),
                        declaration_rules: Vec::new(),
                        form: None,
                        form_changes: vec![AttachedFormChange::AddBasicLandTypes {
                            basic_types: vec![BasicLandType::Island],
                        }],
                        hexproof_from: Vec::new(),
                        hexproof_from_qualities: Vec::new(),
                        granted_abilities: Vec::new(),
                        all_creature_types: false,
                        leveler_bands: None,
                        station_symbols: None,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            source: prov(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let catalog = fixture_catalog_v6(vec![wastes_def, stormtide_def]).expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "intrinsic-mana-offer-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: wastes_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: stormtide_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");
        let ctx = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };
        let expected_id = activation::intrinsic_mana_ability_id(wastes_id, BasicLandType::Island);
        let offers = priority_offers(&state, &catalog, &SeatId(0), ctx).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| {
                matches!(
                    &offer.action,
                    Action::Activate { ability, .. } if ability == &expected_id
                )
            })
            .expect("synthesized Island mana offer");
        let wastes_ref = match offer.action {
            Action::Activate { source, .. } => source,
            _ => unreachable!(),
        };
        apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            ctx,
            offer,
            &Selection {
                choices: Vec::new(),
            },
        )
        .expect("activate synthesized Island");
        assert!(state.object(wastes_ref).unwrap().tapped);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 1, 0, 0, 0, 0]);
    }
}

#[cfg(test)]
mod flashback_life_payment_tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CapabilityProfile, CardProvenance, CardType, ManaColor, ManaCost,
        Operation, fixture_catalog_v6,
    };
    use crate::game::events::{event_at, events_after, tail};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn flashback_card(id: &str, life_payment: u32, cost: Option<CostSpec>) -> CardDefinition {
        let pin = "4".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Deep Analysis Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: cost,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:flashback"),
                    kind: AbilityKind::CastPermission {
                        permission: CastPermission::Flashback {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0, 1, 0, 0, 0, 0],
                            },
                            life_payment,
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
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn flashback_state(catalog: &Catalog, card_id: &str, life: i32, zone: Zone) -> (State, ObjectRef) {
        let state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "flashback-life-payment-test".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: card_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .expect("fixture state");
        let obj_id = state.objects_in(SeatId(0), zone)[0];
        let obj_ref = state.card(obj_id).expect("fixture card").reference();
        (state, obj_ref)
    }

    #[test]
    fn flashback_life_payment_extracts_and_validates_totals() {
        let free_id = "00000000-0000-0000-0000-000000000401";
        let paid_id = "00000000-0000-0000-0000-000000000402";
        let free_def = flashback_card(free_id, 0, None);
        let paid_def = flashback_card(paid_id, 3, None);
        let v5_catalog = Catalog::from_lowered_card(
            free_def.clone(),
            Vec::new(),
            5,
            CapabilityProfile::CommanderReview,
        )
        .expect("v5 catalog");
        let v6_catalog = fixture_catalog_v6(vec![paid_def.clone()]).expect("v6 catalog");
        let decl = CostDeclaration {
            cast_method: CastMethod::Flashback,
            ..CostDeclaration::default()
        };

        assert_eq!(flashback_life_payment(&free_def, CastMethod::Flashback), 0);
        assert_eq!(flashback_life_payment(&paid_def, CastMethod::Flashback), 3);
        assert_eq!(flashback_life_payment(&paid_def, CastMethod::Printed), 0);

        assert_eq!(
            expected_flashback_life_total(&v5_catalog, None, &decl, 0).unwrap(),
            0
        );
        assert!(expected_flashback_life_total(&v5_catalog, None, &decl, 3).is_err());
        assert_eq!(
            expected_flashback_life_total(&v6_catalog, None, &decl, 3).unwrap(),
            3
        );
        assert!(expected_flashback_life_total(&v6_catalog, None, &decl, i32::MAX as u32 + 1).is_err());

        let x_spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert!(expected_flashback_life_total(&v6_catalog, Some(&x_spec), &decl, 3).is_err());
        let x_decl = CostDeclaration {
            announced_x: Some(2),
            ..decl.clone()
        };
        assert_eq!(
            expected_flashback_life_total(&v6_catalog, Some(&x_spec), &x_decl, 3).unwrap(),
            5
        );
        let overflow_decl = CostDeclaration {
            announced_x: Some(i32::MAX as u32),
            ..decl.clone()
        };
        assert!(
            expected_flashback_life_total(&v6_catalog, Some(&x_spec), &overflow_decl, 3).is_err()
        );

        let fixed_spec = CostSpec {
            objects: vec![ObjectCost::LifePayment { amount: 1 }],
            ..x_spec
        };
        assert!(expected_flashback_life_total(&v6_catalog, Some(&fixed_spec), &decl, 3).is_err());
    }

    #[test]
    fn commit_flashback_life_payment_emits_life_changed_and_fails_closed() {
        let free_id = "00000000-0000-0000-0000-000000000403";
        let paid_id = "00000000-0000-0000-0000-000000000404";
        let v5_catalog = Catalog::from_lowered_card(
            flashback_card(free_id, 0, None),
            Vec::new(),
            5,
            CapabilityProfile::CommanderReview,
        )
        .expect("v5");
        let v6_catalog = fixture_catalog_v6(vec![flashback_card(paid_id, 3, None)]).expect("v6");

        // Rejects non-stack zone, schema < v6, zero/overflow, and insufficient life atomically.
        let (mut gy_state, gy_ref) = flashback_state(&v6_catalog, paid_id, 20, Zone::Graveyard);
        let gy_cursor = tail(&gy_state);
        assert!(
            commit_flashback_life_payment(&mut gy_state, &v6_catalog, SeatId(0), gy_ref, 3)
                .is_err()
        );
        assert_eq!(gy_state.player(SeatId(0)).unwrap().life, 20);
        assert!(events_after(&gy_state, gy_cursor).is_empty());

        let (mut state, source) = flashback_state(&v6_catalog, paid_id, 20, Zone::Graveyard);
        let movement =
            ZoneProposal::for_object(&state, source, Zone::Stack, Some(SeatId(0))).unwrap();
        let arrival = move_zone(&mut state, &v6_catalog, movement).expect("move to stack");
        let spell = arrival.object;

        let cursor = tail(&state);
        assert!(commit_flashback_life_payment(&mut state, &v5_catalog, SeatId(0), spell, 3).is_err());
        assert!(commit_flashback_life_payment(&mut state, &v6_catalog, SeatId(0), spell, 0).is_err());
        assert!(
            commit_flashback_life_payment(
                &mut state,
                &v6_catalog,
                SeatId(0),
                spell,
                i32::MAX as u32 + 1
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert!(events_after(&state, cursor).is_empty());

        // Succeeds under v6, deducts 3 life, and seals a nonzero LifeChanged event.
        let event_id =
            commit_flashback_life_payment(&mut state, &v6_catalog, SeatId(0), spell, 3)
                .expect("commit flashback life");
        assert_ne!(event_id.0, 0);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(matches!(
            event_at(&state, event_id).map(|row| &row.kind),
            Some(EventKind::LifeChanged {
                seat: SeatId(0),
                delta: -3,
            })
        ));
        let decl = CostDeclaration {
            cast_method: CastMethod::Flashback,
            ..CostDeclaration::default()
        };
        let paid = seal_paid_cost_receipt(
            SeatId(0),
            source,
            format!("{paid_id}:spell"),
            decl,
            [0, 1, 0, 0, 0, 1],
            Vec::new(),
            Some(Zone::Graveyard),
            false,
            Vec::new(),
            Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(event_id),
            }),
            None,
            None,
        )
        .expect("seal flashback paid cost receipt");
        assert_eq!(
            paid.activation_price.and_then(|price| price.life_payment),
            Some(event_id)
        );
        assert_eq!(paid.validate_life_payment_receipt(None).unwrap(), 0);

        // Insufficient life fails closed with zero mutation.
        let (mut low_state, low_source) = flashback_state(&v6_catalog, paid_id, 2, Zone::Graveyard);
        let low_move =
            ZoneProposal::for_object(&low_state, low_source, Zone::Stack, Some(SeatId(0))).unwrap();
        let low_spell = move_zone(&mut low_state, &v6_catalog, low_move)
            .expect("move to stack")
            .object;
        let low_cursor = tail(&low_state);
        assert!(
            commit_flashback_life_payment(&mut low_state, &v6_catalog, SeatId(0), low_spell, 3)
                .is_err()
        );
        assert_eq!(low_state.player(SeatId(0)).unwrap().life, 2);
        assert!(events_after(&low_state, low_cursor).is_empty());
    }
}
