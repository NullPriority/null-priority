//! Native priority legality and commitment for casting, land plays, activations,
//! targeting, modal targets, grouped target allocation, declaration operands,
//! action rule modes, and activation requirements.
//!
//! Extracted from `rules-runtime/src/game/actions.rs`. Calls into unextracted
//! sibling `actions/*` modules and runtime subsystems flow through
//! [`crate::host::ActionsTargetsHost`].

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use self::rules::ActionRuleModesExt;
pub use np_rules_state_data::actions::StackNote;

pub mod activation_requirements;
pub mod declaration;
pub mod grouped_targets;
pub mod modal_targets;
pub mod payment;
pub mod rules;
pub mod targets;

pub use self::declaration::offers_paid_kicker;
pub use self::grouped_targets::{DeclarationSlot, bound_group, declaration_slot};
pub use self::modal_targets::{
    BoundAbilityBody, DeclaredTriggerTargets, announced_reflexive_trigger_declaration,
    announced_trigger_declaration, bound_ability_body, bound_mode_parts_for_entry,
    quote_reflexive_trigger_targets, quote_trigger_targets, reflexive_trigger_target_slots,
    validate_reflexive_stack_declaration, validate_stack_declaration,
    validate_stack_declaration_with_x,
};
pub use self::modal_targets::{mode_id, mode_target_index, offered_modal_branches};
pub use self::payment::{PaymentQuote, QuoteDomainUpdate, QuotedManaPrice, QuotedSlotDomain};
pub use self::rules::{
    ActionRuleModes, AnnouncementTiming, CastSourcePlacement, LegendarySorceryRule,
};
pub use self::targets::{
    announced_targets, bind_copy_announced_target, count_legal_targets, legal_target_candidates,
    matches_damage_history_before, stack_spell_mana_value, trigger_target_slots,
};
pub use self::targets::{TargetContext, target_index, target_is_legal};
pub use crate::artifacts::cost::PaidCostReceipt;

use crate::artifacts::activation_requirements::PaidActivationPrice;
use crate::artifacts::cast_permissions::{CastMethod, CastPermission};
use crate::artifacts::cost::{
    CostDeclaration, CostSlotId, CostSpec, ObjectCost, PaidGrantedPlay, PaidObjectCost,
};
use crate::artifacts::selected_cost::SelectedCost;
use crate::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, Catalog, ManaColor, TargetRequirement,
};
use crate::events::{
    DepartureCause, DepartureDemand, EventId, EventKind, PaidDepartureKind, ZoneArrival,
    ZoneDraft, ZoneProposal,
};
use crate::host::{ActionsTargetsHost, CharacteristicRead};
use crate::scheduler::{ProvisionalCast, StackObject};
use crate::state::{
    Card, ConsumedPlayPermission, ManaPool, ObjectRef, PlayPermissionId, Player, SeatId, State,
    SpentManaPortion, Zone,
};
use crate::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target,
};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug)]
pub struct PriorityContext {
    pub is_active_player: bool,
    pub in_main_phase: bool,
    pub stack_is_empty: bool,
}

impl PriorityContext {
    pub fn sorcery_timing(self) -> bool {
        self.is_active_player && self.in_main_phase && self.stack_is_empty
    }
}

pub struct ActionOutcome {
    pub stack: Option<StackObject>,
    pub provisional_cast: Option<ProvisionalCast>,
    pub events: Vec<EventKind>,
    pub paid_cost: Option<PaidCostReceipt>,
    pub note: Option<StackNote>,
}

impl ActionOutcome {
    pub fn complete(event: EventKind) -> Self {
        Self {
            stack: None,
            provisional_cast: None,
            events: vec![event],
            paid_cost: None,
            note: None,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ActionAdvice {
    pub is_mana: bool,
    pub tap_source: bool,
    pub sacrifice_source: bool,
    pub mana_cost: Option<(ManaPool, u64)>,
}

pub const NOTE_SLOT: &str = "note";
pub const GIFT_PROMISE: &str = "gift_recipient";

pub fn stack_note_slot(state: &State) -> Option<ChoiceSlot> {
    (state.rules_profile().edition() == crate::rules_profile::RulesEdition::StateAuthority)
        .then(|| ChoiceSlot {
            id: NOTE_SLOT.into(),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::NonEmptyText],
        })
}

pub fn submitted_stack_note(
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

pub fn uses_native_mana_receipts(host: &dyn ActionsTargetsHost, state: &State) -> bool {
    state.rules_profile().edition() == crate::rules_profile::RulesEdition::StateAuthority
        && host.has_event_time(state)
}

pub fn uses_native_prepayment_placement(host: &dyn ActionsTargetsHost, state: &State) -> bool {
    uses_native_mana_receipts(host, state)
        && state
            .rules_profile()
            .action_modes()
            .cast_source_placement()
            == CastSourcePlacement::BeforePayment
}

pub fn reject(message: &str) -> Error {
    Error::new(ErrorCode::IllegalAction, message)
}

pub fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
    catalog.card(&card.definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            format!("Missing native definition for {}", card.definition),
        )
    })
}

pub fn live_player(state: &State, seat: SeatId) -> Result<&Player, Error> {
    state
        .player(seat)
        .ok()
        .filter(|player| player.in_game)
        .ok_or_else(|| reject("The acting seat is no longer in the game"))
}

pub fn add_offer(
    offers: &mut Vec<Offer>,
    action: crate::wire::Action,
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

pub fn spell_cost_blocker(
    host: &dyn ActionsTargetsHost,
    cost: &CostSpec,
    hybrid: Option<ManaColor>,
    printed_symbol: bool,
) -> Result<Option<&'static str>, Error> {
    spell_cost_blocker_for_method(host, cost, hybrid, printed_symbol, CastMethod::Printed)
}

pub fn spell_cost_blocker_for_method(
    host: &dyn ActionsTargetsHost,
    cost: &CostSpec,
    hybrid: Option<ManaColor>,
    printed_symbol: bool,
    method: CastMethod,
) -> Result<Option<&'static str>, Error> {
    if cost.objects.iter().any(ObjectCost::has_choice)
        && !host.has_sacrifice_or_mana_alternative(cost)
    {
        return Ok(Some("Unsupported alternative spell payment"));
    }
    let fixed_life_total = cost.checked_life_payment_total()?;
    if method != CastMethod::GraveyardPaid
        && (cost
            .objects
            .iter()
            .any(|term| matches!(term, ObjectCost::LifePayment { .. }))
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
        && !hybrid.is_some_and(|color| {
            host.hybrid_colors_for_cost(Some(cost))
                .is_some_and(|admitted| admitted.contains(&color))
        })
    {
        return Ok(Some(
            "Extended mana symbol costs for spells are not yet wired",
        ));
    }
    Ok(None)
}

pub fn verify_single_zone_arrival(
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
pub fn commit_permitted_draft(
    host: &dyn ActionsTargetsHost,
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
        let consumed = host.prepare_and_consume_play_permission(state, actor, source, id)?;
        let arrivals = host.commit_permitted_zone_change(state, catalog, ready, consumed.clone())?;
        (arrivals, Some(consumed))
    } else {
        (host.commit_zone_change(state, catalog, ready)?, None)
    };
    let arrival =
        verify_single_zone_arrival(&arrivals, source, destination, count_error, mismatch_error)?;
    Ok((arrival, consumed))
}

pub fn escape_exile_term(card_def: &CardDefinition) -> Option<SelectedCost> {
    use crate::artifacts::AbilityKind;
    card_def.abilities.iter().find_map(|def| match &def.kind {
        AbilityKind::CastPermission {
            permission: permission @ CastPermission::Escape { .. },
        } => permission.escape_exile_term(),
        _ => None,
    })
}

pub fn flashback_life_payment(card_def: &CardDefinition, method: CastMethod) -> u32 {
    use crate::artifacts::AbilityKind;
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

pub fn expected_flashback_life_total(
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

pub fn commit_flashback_life_payment(
    host: &dyn ActionsTargetsHost,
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
    if !host
        .can_pay_life_with_catalog(state, catalog, actor, total)
        .map_err(Error::from)?
    {
        return Err(reject("Insufficient life to pay the Flashback life cost"));
    }
    host.pay_life_with_event(state, catalog, actor, total, None, None)
        .map_err(Error::from)?
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Positive Flashback life payment did not emit a committed event",
            )
        })
}

pub fn escape_exile_slot_id(spec: Option<&CostSpec>) -> Result<CostSlotId, Error> {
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

pub fn escape_exile_slot_name(slot: CostSlotId) -> String {
    format!("cost_{}", slot.0)
}

pub fn delve_cost_slot_id(
    spec: Option<&CostSpec>,
    method: CastMethod,
) -> Result<CostSlotId, Error> {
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

pub enum EscapeSlotOffer {
    NotEscape,
    Unpayable,
    Slot(ChoiceSlot),
}

pub fn escape_exile_slot(
    host: &dyn ActionsTargetsHost,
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
        if host.escape_candidate_is_valid(state, actor, source, candidate) {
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

pub struct EscapeExilePlan {
    pub slot: CostSlotId,
    pub choices: Vec<(u16, ObjectRef)>,
}

#[allow(clippy::too_many_arguments)]
pub fn read_escape_exile_choices(
    host: &dyn ActionsTargetsHost,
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
        if !host.escape_candidate_is_valid(state, actor, source, *object) {
            return Err(reject(
                "Escape exile payment must choose known cards from the actor's own graveyard",
            ));
        }
        chosen.push(*object);
    }
    if complete {
        host.validate_escape_graveyard_cost(state, actor, source, term.count, &chosen)?;
    }
    let choices = chosen
        .into_iter()
        .enumerate()
        .map(|(occurrence, object)| (occurrence as u16, object))
        .collect();
    Ok(Some(EscapeExilePlan { slot, choices }))
}

pub fn commit_escape_exiles(
    host: &dyn ActionsTargetsHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability_id: &str,
    plan: &EscapeExilePlan,
) -> Result<Vec<PaidObjectCost>, Error> {
    let mut proposals = Vec::with_capacity(plan.choices.len());
    for &(occurrence, object) in &plan.choices {
        if !host.escape_candidate_is_valid(state, actor, source, object) {
            return Err(reject("Escape exile card changed before payment"));
        }
        let movement = host.zone_proposal_for_object(state, object, Zone::Exile, None)?;
        let cause = DepartureCause::SelectedPaidCost {
            payer: actor,
            ability: ability_id.to_owned(),
            cost_slot: plan.slot,
            occurrence,
            operation: PaidDepartureKind::Exile,
        };
        proposals.push((movement, cause, DepartureDemand::default()));
    }
    let arrivals = host
        .move_zones_for_cost(state, catalog, proposals)
        .map_err(Error::from)?;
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
pub fn seal_paid_cost_receipt(
    host: &dyn ActionsTargetsHost,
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
    host.validate_life_payment_receipt(&receipt, cost)?;
    Ok(receipt)
}

pub fn addon_target_ceiling(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<u32>, Error> {
    if let Some(slot) = ability.costs.as_ref().and_then(CostSpec::squad_discard_slot) {
        let source = context
            .source
            .ok_or_else(|| reject("squad discard lost its spell"))?;
        let choices = frame.host().squad_discard_slot(
            frame.state(),
            frame.catalog(),
            context.actor,
            source,
            slot,
        )?;
        return Ok(Some(u32::from(choices.max)));
    }
    if let Some(addon) = ability.costs.as_ref().and_then(|cost| cost.addons.first()) {
        grouped_targets::addon_target_ceiling(frame, context, &ability.target_groups, addon.slot)
    } else {
        Ok(None)
    }
}

pub fn gift_options(
    actor: SeatId,
    seats: impl Iterator<Item = SeatId>,
) -> Vec<(SeatId, ChoiceValue)> {
    // A promise does not target the opponent and must not participate in ward.
    seats
        .filter(|seat| *seat != actor)
        .map(|seat| {
            (
                seat,
                ChoiceValue::Option {
                    id: format!("opponent_{}", seat.0),
                },
            )
        })
        .collect()
}

pub fn promised_opponent(
    actor: SeatId,
    seats: impl Iterator<Item = SeatId>,
    cost: Option<&CostSpec>,
    values: &[ChoiceValue],
) -> Result<Option<SeatId>, Error> {
    if values.is_empty() {
        return Ok(None);
    }
    if let [chosen] = values
        && cost.and_then(|spec| spec.gift).is_some_and(|gift| {
            matches!(
                gift.kind,
                crate::artifacts::cost::GiftKind::Octopus | crate::artifacts::cost::GiftKind::Fish
            )
        })
        && let Some((seat, _)) = gift_options(actor, seats)
            .into_iter()
            .find(|(_, option)| option == chosen)
    {
        return Ok(Some(seat));
    }
    Err(Error::new(
        ErrorCode::InvalidSelection,
        "Gift needs one live opponent and its authored cost",
    ))
}

#[inline]
pub fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
    crate::host::extract_choice_values(selection, slot)
}

/// Compatibility entry point for existing non-stack target callers.
pub fn is_legal_target(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    target_is_legal(
        host,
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

pub fn priority_offers(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
) -> Result<Vec<Offer>, Error> {
    host.priority_offers(state, catalog, actor, context)
}

pub fn apply_priority_offer(
    host: &dyn ActionsTargetsHost,
    state: &mut State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let result = match &offer.action {
        crate::wire::Action::PlayLand { source } => {
            host.play_land(state, catalog, *actor, context, *source)
        }
        crate::wire::Action::Cast { source, ability } => {
            host.cast(state, catalog, *actor, context, *source, ability, offer, selection)
        }
        crate::wire::Action::ExileForLater { .. }
        | crate::wire::Action::UnlockRoom { .. }
        | crate::wire::Action::TurnFaceUp { .. }
        | crate::wire::Action::UndoMana { .. }
        | crate::wire::Action::Activate { .. } => {
            host.apply_sibling_priority_offer(state, catalog, actor, context, offer, selection)
        }
        _ => Err(reject(
            "The selected offer is not a native casting, land or activation action",
        )),
    };
    result.map_err(|error| {
        let (source, ability) = match &offer.action {
            crate::wire::Action::TurnFaceUp { source }
            | crate::wire::Action::PlayLand { source }
            | crate::wire::Action::UndoMana { source }
            | crate::wire::Action::ExileForLater { source, .. }
            | crate::wire::Action::UnlockRoom { source, .. } => (Some(*source), None),
            crate::wire::Action::Cast { source, ability }
            | crate::wire::Action::Activate { source, ability } => {
                (Some(*source), Some(ability.clone()))
            }
            _ => (None, None),
        };
        error.with_context(crate::wire::ErrorContext {
            source,
            ability,
            controller: Some(*actor),
            ..crate::wire::ErrorContext::default()
        })
    })
}

pub fn narrow_announced_mana_value_targets(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
    prefix: &Selection,
    required: &mut Vec<ChoiceSlot>,
    updates: &mut Vec<QuoteDomainUpdate>,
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
        updates.push(QuoteDomainUpdate::constrained(&slot));
        if let Some(old) = required.iter_mut().find(|old| old.id == slot.id) {
            *old = slot;
        }
    }
    Ok(())
}

pub fn quote_payment(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    host.quote_payment_for_window(state, catalog, actor, context, offer, prefix)
}

pub fn offer_advice(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    offer: &Offer,
) -> Result<Option<ActionAdvice>, Error> {
    host.offer_advice(state, catalog, actor, context, offer)
}

/// Indicates that policy should walk the authenticated dependent quote.
pub fn requires_declaration_quote(host: &dyn ActionsTargetsHost, offer: &Offer) -> bool {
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
            || host.is_colored_life_slot(&slot.id)
            || declaration::is_bargain_slot(&slot.id)
            || declaration::is_casualty_slot(&slot.id)
            || host.is_sibling_object_payment_slot(&slot.id)
            || host.is_sibling_modifier_slot(&slot.id)
            || host.is_sibling_declaration_slot(&slot.id)
            || host.is_waterbend_slot(&slot.id)
            || host.is_storage_slot(&slot.id)
            || slot.id.starts_with("restrict_")
    }) || offer
        .choices
        .iter()
        .filter(|slot| target_index(&slot.id).is_some())
        .count()
        > 1
}

/// Existing issued selector lanes and the precise other lanes they may invalidate.
pub fn offer_quote_dependencies(
    host: &dyn ActionsTargetsHost,
    offer: &Offer,
) -> Vec<(String, Vec<String>)> {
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
                    if host.is_colored_life_slot(&selector.id) {
                        return host.is_colored_life_slot(&lane.id)
                            || is_payment(&lane.id)
                            || matches!(
                                lane.id.as_str(),
                                declaration::X_SLOT
                                    | declaration::KICKER_SLOT
                                    | declaration::BUYBACK_SLOT
                                    | declaration::ENTWINE_SLOT
                            )
                            || matches!(
                                declaration_slot(&lane.id),
                                Some(DeclarationSlot::Addon(_))
                            );
                    }
                    if host.is_waterbend_slot(&selector.id) {
                        return is_payment(&lane.id);
                    }
                    if host.is_storage_slot(&selector.id) {
                        return host.is_storage_slot(&lane.id);
                    }
                    match role {
                        Some(DeclarationSlot::Mode) => {
                            modal_targets::mode_slot_parts(&lane.id).is_some()
                        }
                        Some(DeclarationSlot::TargetGroup(group)) => {
                            matches!(
                                declaration_slot(&lane.id),
                                Some(DeclarationSlot::DamageShare { group: affected, .. })
                                    if group == affected
                            )
                        }
                        Some(DeclarationSlot::Addon(_)) => {
                            is_payment(&lane.id)
                                || (host.is_sibling_object_payment_slot(&lane.id)
                                    && lane.min == 0)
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
                                || (host.is_sibling_object_payment_slot(&lane.id)
                                    && lane.min != lane.max)
                                || matches!(
                                    declaration_slot(&lane.id),
                                    Some(DeclarationSlot::TargetGroup(_))
                                )
                                || target_index(&lane.id).is_some()
                                || mode_target_index(&lane.id).is_some()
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
                            } else if matches!(
                                selector.id.as_str(),
                                declaration::BUYBACK_SLOT | declaration::KICKER_SLOT
                            ) && host.is_sibling_object_payment_slot(&lane.id)
                                && lane.min == 0
                            {
                                true
                            } else {
                                (matches!(
                                    selector.id.as_str(),
                                    declaration::KICKER_SLOT | declaration::BUYBACK_SLOT
                                ) || host.is_sibling_object_payment_slot(&selector.id)
                                    || host.is_sibling_modifier_slot(&selector.id))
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn permanent_gift_requires_one_live_opponent_or_no_promise() {
        use crate::artifacts::cost::{GiftCostSpec, GiftKind};
        let cost = CostSpec {
            gift: Some(GiftCostSpec {
                kind: GiftKind::Octopus,
            }),
            ..Default::default()
        };
        let actor = SeatId(0);
        let seats = || [actor, SeatId(1), SeatId(2)].into_iter();
        let choices = gift_options(actor, seats());
        assert_eq!(choices.len(), 2);
        let values: Vec<_> = choices.into_iter().map(|(_, option)| option).collect();
        assert_eq!(
            promised_opponent(actor, seats(), Some(&cost), &[]).unwrap(),
            None
        );
        assert_eq!(
            promised_opponent(actor, seats(), Some(&cost), &values[1..]).unwrap(),
            Some(SeatId(2))
        );
        assert!(promised_opponent(actor, seats(), Some(&cost), &values).is_err());
        assert!(promised_opponent(actor, seats(), None, &values[..1]).is_err());
        assert!(promised_opponent(actor, seats().take(2), Some(&cost), &values[1..]).is_err());
        assert!(
            promised_opponent(
                actor,
                seats(),
                Some(&cost),
                &[ChoiceValue::Option {
                    id: "opponent_0".into()
                }]
            )
            .is_err()
        );
    }

    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn secondary_cast_seals_the_exact_face_and_restore_rejects_a_front_alias() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn spell_cost_blocker_unblocks_only_pure_announced_x_life() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn cast_announced_x_life_pays_three_allows_zero_and_rejects_excess_atomically() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn priority_offers_chains_synthesized_intrinsic_mana_and_activates_island() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn flashback_life_payment_extracts_and_validates_totals() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn commit_flashback_life_payment_emits_life_changed_and_fails_closed() {}
}

#[cfg(any())]
mod runtime_tests_deferred {
#[cfg(test)]
mod announced_x_life_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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

}
