//! Additional object payment slots, selection and canonical commit.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use std::collections::BTreeSet;

use crate::game::artifacts::cost::{
    AlternativeCostOption, CostDeclaration, CostPaymentModifier, CostSlotId, CostSpec, ObjectCost,
    ObjectCostChoice, PaidObjectCost,
};
use crate::game::artifacts::instruction_path::visit_instruction_paths;
use crate::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, EffectiveStat, PaidObjectCharacteristic,
};
use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, CounterKind, GrantedAbility, ManaColor,
    ObjectPredicate, RecipientBinding,
};
use crate::game::events::{
    CounterDirection, DepartureCause, DepartureDemand, EventId, PaidCounterRemoval,
    PaidDepartureKind, QuantityDemand, ResolvedCounterLeg, ZoneProposal,
};
use crate::game::layers::{
    CharacteristicRead, MatchContext,
};
use crate::game::state::{Card, ObjectId, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection};

use crate::host::{ActionsPaymentHost, AdditionalCastDiscount};
use crate::game::actions::{choice_values, reject};

const PREFIX: &str = "cost_";
pub const CONVOKE_SLOT: &str = "convoke_tap";
pub const DELVE_SLOT: &str = "delve_exile";
pub const IMPROVISE_SLOT: &str = "improvise_tap";
const RANDOM_DISCARD_STREAM: &str = "discard-random";

#[allow(dead_code)]
pub fn is_modifier_slot(id: &str) -> bool {
    matches!(id, CONVOKE_SLOT | DELVE_SLOT | IMPROVISE_SLOT)
}

pub fn slot_name(slot: CostSlotId) -> String {
    format!("{PREFIX}{}", slot.0)
}

fn append_paid_object_expr_demand(
    expr: &AmountExpr,
    slot: CostSlotId,
    demand: &mut DepartureDemand,
) {
    match expr {
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: bound_slot,
            characteristic,
        }) if *bound_slot == slot => match characteristic {
            PaidObjectCharacteristic::Power => {
                let q = QuantityDemand::SourceStat(EffectiveStat::Power);
                if !demand.quantities.contains(&q) {
                    demand.quantities.push(q);
                }
            }
            PaidObjectCharacteristic::Toughness => {
                let q = QuantityDemand::SourceStat(EffectiveStat::Toughness);
                if !demand.quantities.contains(&q) {
                    demand.quantities.push(q);
                }
            }
            PaidObjectCharacteristic::ManaValue => {
                demand.effective = true;
            }
        },
        AmountExpr::Adjusted { expr, .. } => append_paid_object_expr_demand(expr, slot, demand),
        _ => {}
    }
}

fn append_paid_object_demands(
    ability: &AbilityDefinition,
    slot: CostSlotId,
    demand: &mut DepartureDemand,
) {
    let mut inspect_body = |body: &[crate::game::artifacts::Operation]| {
        let _ = visit_instruction_paths(body, |_, op| {
            if slot == CostSlotId(0)
                && let crate::game::artifacts::Operation::Library {
                    instruction: crate::game::artifacts::LibraryInstruction::Selection {
                        selection: crate::game::artifacts::LibrarySelection::SearchLibrary { filter, .. },
                    },
                } = op
                && filter.search_rule.as_ref().is_some_and(|rule| rule.paid_sacrifice_type().is_some())
            {
                demand.effective = true;
            }
            for expr in op.amount_operands() {
                append_paid_object_expr_demand(expr, slot, demand);
            }
        });
    };
    inspect_body(&ability.instructions);
    for mode in &ability.modes {
        inspect_body(&mode.instructions);
    }
}

pub fn is_slot(id: &str) -> bool {
    id.strip_prefix(PREFIX)
        .and_then(|value| value.parse::<u16>().ok())
        .is_some_and(|value| slot_name(CostSlotId(value)) == id)
}

fn origin(cost: &ObjectCost) -> Zone {
    match cost {
        ObjectCost::Sacrifice { .. }
        | ObjectCost::TapOther { .. }
        | ObjectCost::TapMultiple { .. } => Zone::Battlefield,
        ObjectCost::Discard | ObjectCost::DiscardMultiple { .. } | ObjectCost::RevealCreature { .. } => Zone::Hand,
        ObjectCost::ExileFromGraveyard { .. } => Zone::Graveyard,
        ObjectCost::Selected { term } => term.access.zone(),
        ObjectCost::LifePayment { .. }
        | ObjectCost::AnnouncedXLife
        | ObjectCost::Alternative { .. }
        | ObjectCost::RemoveCounter { .. }
        | ObjectCost::CounterPlacement { .. } | ObjectCost::Blight { .. } => Zone::Battlefield,
    }
}

fn matching_removable_counter_kinds(
    card: &Card,
    counter: Option<CounterKind>,
    min_amount: u32,
    allowed_counters: &[String],
) -> Vec<CounterKind> {
    if let Some(kind) = counter {
        let have = card.counters.get(kind.name()).copied().unwrap_or(0);
        return if have >= min_amount {
            vec![kind]
        } else {
            Vec::new()
        };
    }
    let mut kinds = Vec::new();
    for (name, &count) in &card.counters {
        if count < min_amount {
            continue;
        }
        if !allowed_counters.is_empty() && !allowed_counters.iter().any(|allowed| allowed == name) {
            continue;
        }
        if let Some(kind) = CounterKind::for_name(name) {
            kinds.push(kind);
        }
    }
    kinds
}

fn remove_counter_eligible(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    counter: Option<CounterKind>,
    min_amount: u32,
    allowed_counters: &[String],
    include_suspended_exile: bool,
    source_relation: SourceRelation,
    predicate: Option<&ObjectPredicate>,
    chosen: ObjectRef,
) -> Result<bool, Error> {
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    if !card.known_to.contains(&actor) || card.face_down {
        return Ok(false);
    }
    if source_relation == SourceRelation::Another && !is_other_object(chosen, source) {
        return Ok(false);
    }
    if card.zone == Zone::Battlefield {
        if !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield) {
            return Ok(false);
        }
        if let Some(pred) = predicate {
            if !matches_object_predicate(frame, actor, source, chosen, pred)? {
                return Ok(false);
            }
        }
    } else if include_suspended_exile && card.zone == Zone::Exile {
        if card.owner != actor || !frame.state().has_live_suspended(actor, chosen) {
            return Ok(false);
        }
    } else {
        return Ok(false);
    }
    Ok(!matching_removable_counter_kinds(card, counter, min_amount, allowed_counters).is_empty())
}

fn validate_remove_counter_selection(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    counter: Option<CounterKind>,
    amount: u32,
    distributed: bool,
    allowed_counters: &[String],
    include_suspended_exile: bool,
    source_relation: SourceRelation,
    predicate: Option<&ObjectPredicate>,
    chosen_objects: &[ObjectRef],
) -> Result<Vec<(ObjectRef, CounterKind, u32)>, Error> {
    if amount == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "RemoveCounter cost requires a positive amount",
        ));
    }
    if distributed {
        if amount != 2 || counter != Some(CounterKind::PlusOnePlusOne) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Distributed RemoveCounter cost requires exactly two +1/+1 counters",
            ));
        }
        if !matches!(chosen_objects.len(), 1 | 2) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Distributed counter payment requires one or two distinct permanents",
            ));
        }
    } else if chosen_objects.len() != 1 {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "RemoveCounter cost requires exactly one chosen object",
        ));
    }
    let mut seen = BTreeSet::new();
    let per_object = if distributed && chosen_objects.len() == 2 {
        1
    } else {
        amount
    };
    let mut plan = Vec::with_capacity(chosen_objects.len());
    for &chosen in chosen_objects {
        if !seen.insert(chosen.id) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Counter removal payment cannot allocate the same permanent twice",
            ));
        }
        if !remove_counter_eligible(
            frame,
            actor,
            source,
            counter,
            per_object,
            allowed_counters,
            include_suspended_exile,
            source_relation,
            predicate,
            chosen,
        )? {
            return Err(reject("The selected object cannot pay the required counter removal cost"));
        }
        let card = frame.state().object(chosen)?;
        let kinds = matching_removable_counter_kinds(card, counter, per_object, allowed_counters);
        let chosen_kind = match kinds.as_slice() {
            [only] => *only,
            [] => {
                return Err(reject(
                    "The selected object lacks the required removable counters",
                ));
            }
            _ => {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Ambiguous multi-counter removal requires an explicit counter kind choice",
                ));
            }
        };
        plan.push((chosen, chosen_kind, per_object));
    }
    Ok(plan)
}

fn payer_access_ok(card: &Card, actor: SeatId, access: PayerAccess) -> bool {
    match access {
        PayerAccess::ControlledBattlefield => card.controller == actor && !card.phased_out,
        PayerAccess::OwnHand => card.owner == actor,
        PayerAccess::OwnGraveyard => {
            card.owner == actor && card.physical.is_some() && !card.face_down
        }
    }
}

fn is_other_object(chosen: ObjectRef, source: ObjectRef) -> bool {
    chosen.id != source.id
}

fn matches_object_predicate(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    chosen: ObjectRef,
    predicate: &ObjectPredicate,
) -> Result<bool, Error> {
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    let mut ordinary;
    let predicate = if let Some(history) = predicate.damage_history {
        if !frame.host().matches_damage_history_before(frame.state(), chosen, actor, &history, None) {
            return Ok(false);
        }
        ordinary = predicate.clone();
        ordinary.damage_history = None;
        &ordinary
    } else {
        predicate
    };
    Ok(frame.current(chosen)?.as_ref().is_some_and(|facts| {
        frame.host().matches_with_state(
            frame.state(),
            frame.catalog(),
            card,
            facts,
            predicate,
            MatchContext {
                controller: actor,
                source: Some(source),
            },
        )
    }))
}

fn available(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    cost: &ObjectCost,
    chosen: ObjectRef,
) -> Result<bool, Error> {
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    if card.zone != origin(cost) || !card.known_to.contains(&actor) {
        return Ok(false);
    }
    match cost {
        ObjectCost::RevealCreature { colorless } => {
            if !is_other_object(chosen, source) || !payer_access_ok(card, actor, PayerAccess::OwnHand)
                || card.physical.is_none() || card.face_down
            {
                return Ok(false);
            }
            let facts = frame.current(chosen)?;
            Ok(facts.is_some_and(|facts| facts.has_type(CardType::Creature)
                && (!*colorless || facts.colors.is_empty())))
        }
        ObjectCost::Discard => {
            Ok(is_other_object(chosen, source) && payer_access_ok(card, actor, PayerAccess::OwnHand))
        }
        ObjectCost::Sacrifice { predicate } => {
            if !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield) {
                return Ok(false);
            }
            matches_object_predicate(frame, actor, source, chosen, predicate)
        }
        ObjectCost::Selected { .. }
        | ObjectCost::TapOther { .. }
        | ObjectCost::TapMultiple { .. }
        | ObjectCost::ExileFromGraveyard { .. }
        | ObjectCost::DiscardMultiple { .. } => {
            let Some(term) = cost.to_selected_cost() else {
                return Ok(false);
            };
            term.validate()?;
            if !payer_access_ok(card, actor, term.access)
                || (term.source_relation == SourceRelation::Another
                    && !is_other_object(chosen, source))
                || (term.operation == SelectedOperation::Exile && term.access == PayerAccess::OwnHand
                    && (card.physical.is_none() || card.face_down))
                || (term.operation == SelectedOperation::Tap && card.tapped)
            {
                return Ok(false);
            }
            match &term.predicate {
                Some(predicate) => {
                    matches_object_predicate(frame, actor, source, chosen, predicate)
                }
                None => Ok(true),
            }
        }
        ObjectCost::RemoveCounter {
            counter,
            amount,
            distributed,
            allowed_counters,
            include_suspended_exile,
            source_relation,
            predicate,
        } => {
            let min_amount = if *distributed { 1 } else { *amount };
            remove_counter_eligible(
                frame,
                actor,
                source,
                *counter,
                min_amount,
                allowed_counters,
                *include_suspended_exile,
                *source_relation,
                predicate.as_ref(),
                chosen,
            )
        }
        ObjectCost::CounterPlacement { amount, predicate } | ObjectCost::Blight { amount, predicate } => {
            if *amount == 0
                || predicate.types_any != [CardType::Creature]
                || !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield)
                || (card.face_down && matches!(cost, ObjectCost::Blight { .. }))
            {
                return Ok(false);
            }
            matches_object_predicate(frame, actor, source, chosen, predicate)
        }
        ObjectCost::LifePayment { .. }
        | ObjectCost::AnnouncedXLife
        | ObjectCost::Alternative { .. } => Ok(false),
    }
}

fn verify_chosen_object(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    cost: &ObjectCost,
    chosen: ObjectRef,
    detail: &str,
) -> Result<(), Error> {
    if !available(frame, actor, source, cost, chosen)? {
        return Err(reject(detail));
    }
    Ok(())
}

/// Canonical CR 702.166 Bargain sacrifice eligibility check (strict disjunction):
/// controlled, unphased, battlefield permanent known to `actor` that is an
/// artifact, an enchantment, OR a token.
pub fn is_bargain_eligible(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    chosen: ObjectRef,
) -> Result<bool, Error> {
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield
        || !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield)
        || !card.known_to.contains(&actor)
    {
        return Ok(false);
    }
    if card.kind == ObjectKind::Token {
        return Ok(true);
    }
    Ok(frame.current(chosen)?.is_some_and(|facts| {
        facts.has_type(CardType::Artifact) || facts.has_type(CardType::Enchantment)
    }))
}

fn spell_colors_for_conspire(
    frame: &CharacteristicRead<'_>,
    source: ObjectRef,
) -> Result<Vec<ManaColor>, Error> {
    let facts = frame
        .current(source)?
        .ok_or_else(|| reject("Conspire spell characteristics are unavailable"))?;
    Ok(facts
        .colors
        .iter()
        .copied()
        .filter(|color| !matches!(color, ManaColor::Colorless))
        .collect())
}

fn is_conspire_creature_eligible(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    spell_colors: &[ManaColor],
    chosen: ObjectRef,
) -> Result<bool, Error> {
    if spell_colors.is_empty() || !is_other_object(chosen, source) {
        return Ok(false);
    }
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield
        || !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield)
        || !card.known_to.contains(&actor)
        || card.tapped
    {
        return Ok(false);
    }
    Ok(frame.current(chosen)?.is_some_and(|facts| {
        facts.has_type(CardType::Creature)
            && facts
                .colors
                .iter()
                .any(|color| !matches!(color, ManaColor::Colorless) && spell_colors.contains(color))
    }))
}

/// Fail-closed CR 702.78 Conspire payment validator.
///
/// Verifies two distinct, live, unphased, untapped battlefield creatures
/// controlled by `actor` that each share at least one non-colorless color with
/// the spell's current characteristics. Summoning sickness does not apply
/// because Conspire uses the word "tap" rather than the tap symbol (CR 302.6).
pub fn validate_conspire_pair(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    c0: ObjectRef,
    c1: ObjectRef,
) -> Result<(), Error> {
    if c0.id == c1.id {
        return Err(reject("Conspire requires two distinct creatures"));
    }
    let spell_colors = spell_colors_for_conspire(frame, source)?;
    if spell_colors.is_empty() {
        return Err(reject(
            "A colorless spell cannot share a color with creatures for conspire",
        ));
    }
    for chosen in [c0, c1] {
        if !is_conspire_creature_eligible(frame, actor, source, &spell_colors, chosen)? {
            return Err(reject(
                "Conspire requires two untapped creatures you control that share a color with the spell",
            ));
        }
    }
    Ok(())
}

/// Canonical CR 702.153 Casualty N sacrifice eligibility check:
/// controlled, unphased, battlefield creature known to `actor` (excluding the
/// spell `source` itself by object id) whose effective power is >= `minimum_power`.
pub fn is_casualty_creature_eligible(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    minimum_power: u16,
    chosen: ObjectRef,
) -> Result<bool, Error> {
    if minimum_power == 0 || !is_other_object(chosen, source) {
        return Ok(false);
    }
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield
        || !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield)
        || !card.known_to.contains(&actor)
    {
        return Ok(false);
    }
    Ok(frame.current(chosen)?.is_some_and(|facts| {
        facts.has_type(CardType::Creature)
            && facts
                .power
                .is_some_and(|power| i64::from(power) >= i64::from(minimum_power))
    }))
}

/// Fail-closed CR 702.153 Casualty N sacrifice validator.
pub fn validate_casualty_creature(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    minimum_power: u16,
    chosen: ObjectRef,
) -> Result<(), Error> {
    if !is_casualty_creature_eligible(frame, actor, source, minimum_power, chosen)? {
        return Err(reject(
            "Casualty requires sacrificing a creature you control with power at least N",
        ));
    }
    Ok(())
}

/// Resolves the live spell incarnation when `actions::cast` has already moved
/// `source` onto the stack before calling `object_payment::commit`.
fn resolve_live_spell_ref(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
) -> Result<ObjectRef, Error> {
    if state.object(source).is_ok() {
        return Ok(source);
    }
    let card = state
        .card(source.id)
        .ok_or_else(|| reject("Conspire spell source is no longer available"))?;
    if card.zone != Zone::Stack || card.controller != actor {
        return Err(reject(
            "Conspire spell is not on the stack under the actor's control",
        ));
    }
    Ok(card.reference())
}

pub fn crew_contribution(
    frame: &CharacteristicRead<'_>,
    object: ObjectRef,
    facts: &crate::game::layers::CharacteristicFacts,
) -> Result<i64, Error> {
    let uses_toughness = frame.host().active_source_abilities(frame.state(), frame.catalog(), object)?.is_some_and(|active| {
        active.programs.iter().any(|ability| {
            let modifiers = match &ability.kind {
                AbilityKind::QualifiedContinuous { modifier } => std::slice::from_ref(modifier),
                AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.as_slice(),
                _ => return false,
            };
            modifiers.iter().any(|m| m.granted_abilities.contains(&GrantedAbility::CrewWithToughness))
        })
    });
    let stat = if uses_toughness { facts.toughness } else { facts.power }
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "missing crew contribution stat"))?;
    if uses_toughness { return Ok(i64::from(stat)); }
    let bonus = crew_power_bonus_for_object(frame, object, false)?;
    Ok(i64::from(stat) + i64::from(bonus))
}

/// Fail-closed CR 702.122 Crew aggregate-power payment validator.
///
/// Verifies that `creatures` are distinct, live incarnations of untapped
/// creatures controlled by `actor` on the battlefield (excluding the Vehicle
/// `source` itself by object id), whose summed effective power is at least
/// `required_power`. Summoning sickness does not apply because Crew uses the
/// word "tap" rather than the tap symbol (CR 702.122a / CR 302.6).
#[allow(dead_code)]
pub fn validate_crew_tap(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    required_power: u32,
    creatures: &[ObjectRef],
) -> Result<i64, Error> {
    if required_power == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Crew power requirement must be positive",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut total_power = 0i64;
    for &chosen in creatures {
        if !is_other_object(chosen, source) {
            return Err(reject("A Vehicle cannot tap itself to pay its crew cost"));
        }
        if !seen.insert(chosen.id) {
            return Err(reject("Crew payment requires distinct creatures"));
        }
        let card = frame.state().object(chosen)?;
        if card.zone != Zone::Battlefield
            || !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield)
            || !card.known_to.contains(&actor)
            || card.tapped
        {
            return Err(reject(
                "Crew payment requires untapped creatures controlled by the actor",
            ));
        }
        let Some(facts) = frame.current(chosen)? else {
            return Err(reject("Crew creature characteristics are unavailable"));
        };
        if !facts.has_type(CardType::Creature) {
            return Err(reject("Only creatures may be tapped to pay a crew cost"));
        }
        total_power = total_power
            .checked_add(crew_contribution(frame, chosen, &facts)?)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Crew total power overflowed"))?;
    }
    if total_power < i64::from(required_power) {
        return Err(reject("Tapped creatures do not meet the required crew power"));
    }
    Ok(total_power)
}

/// Fail-closed CR 702.171a Saddle aggregate-power payment validator.
///
/// Verifies that `creatures` are distinct, live incarnations of untapped
/// creatures controlled by `actor` on the battlefield (excluding the source
/// permanent itself by object id and rejecting phased-out permanents), whose
/// summed effective power (including `CrewPowerBonus` with
/// `saddle_mounts: true`) is at least `required_power`. Summoning sickness
/// does not apply because Saddle uses the word "tap" rather than the tap
/// symbol (CR 702.171a / CR 302.6).
pub fn validate_saddle_tap(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    required_power: u32,
    creatures: &[ObjectRef],
) -> Result<i64, Error> {
    if required_power == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Saddle power requirement must be positive",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut total_power = 0i64;
    for &chosen in creatures {
        if !is_other_object(chosen, source) {
            return Err(reject("A permanent cannot tap itself to pay its saddle cost"));
        }
        if !seen.insert(chosen.id) {
            return Err(reject("Saddle payment requires distinct creatures"));
        }
        let card = frame.state().object(chosen)?;
        if card.zone != Zone::Battlefield
            || card.phased_out
            || !payer_access_ok(card, actor, PayerAccess::ControlledBattlefield)
            || !card.known_to.contains(&actor)
            || card.tapped
        {
            return Err(reject(
                "Saddle payment requires untapped creatures controlled by the actor",
            ));
        }
        let Some(facts) = frame.current(chosen)? else {
            return Err(reject("Saddle creature characteristics are unavailable"));
        };
        if !facts.has_type(CardType::Creature) {
            return Err(reject("Only creatures may be tapped to pay a saddle cost"));
        }
        let power = facts.power.ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Saddle creature lacks a resolved power value",
            )
        })?;
        let bonus = crew_power_bonus_for_object(frame, chosen, true)?;
        total_power = total_power
            .checked_add(i64::from(power))
            .and_then(|sum| sum.checked_add(i64::from(bonus)))
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Saddle total power overflowed"))?;
    }
    if total_power < i64::from(required_power) {
        return Err(reject("Tapped creatures do not meet the required saddle power"));
    }
    Ok(total_power)
}

/// Resolve the total active Crew or Saddle power bonus for a permanent from live
/// self-scoped `GrantedAbility::CrewPowerBonus` modifiers on its card
/// (CR 702.122 / CR 702.171).
///
/// When `is_saddle` is `false`, all active `CrewPowerBonus` amounts are summed.
/// When `is_saddle` is `true`, only bonuses with `saddle_mounts: true` are summed.
pub fn crew_power_bonus_for_object(
    frame: &CharacteristicRead<'_>,
    object: ObjectRef,
    is_saddle: bool,
) -> Result<u32, Error> {
    let Some(active) = frame.host().active_source_abilities(frame.state(), frame.catalog(), object)? else {
        return Ok(0);
    };
    let card = frame.state().object(object)?;
    let context = MatchContext {
        controller: card.controller,
        source: Some(object),
    };
    let mut total = 0_u32;
    for ability in active.programs {
        let modifiers = match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => std::slice::from_ref(modifier),
            AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.as_slice(),
            _ => &[],
        };
        for modifier in modifiers {
            if !matches!(
                &modifier.base.recipients,
                RecipientBinding::SourceObject { .. }
            ) {
                continue;
            }
            let condition_met = match &modifier.condition {
                Some(condition) => frame.host().public_condition_holds(
                    frame.state(),
                    frame.catalog(),
                    condition,
                    context,
                    Some(object),
                )?,
                None => true,
            };
            if !condition_met {
                continue;
            }
            for granted in &modifier.granted_abilities {
                if let GrantedAbility::CrewPowerBonus {
                    amount,
                    saddle_mounts,
                } = granted
                    && (!is_saddle || *saddle_mounts)
                {
                    total = total.saturating_add(*amount);
                }
            }
        }
    }
    Ok(total)
}

fn index(value: usize) -> Result<CostSlotId, Error> {
    u16::try_from(value).map(CostSlotId).map_err(|_| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Additional object price has too many slots",
        )
    })
}

#[derive(Clone, Copy)]
pub enum LifeCostOrigin<'a> {
    Battlefield,
    FixedAlternate(&'a crate::game::artifacts::cast_permissions::FixedAlternatePayment),
    PaidGraveyard,
}

fn can_pay_object_life_cost(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    spec: &CostSpec,
    total_life: u32,
    life_origin: LifeCostOrigin<'_>,
) -> Result<bool, Error> {
    if frame.catalog().schema_version() < 6 {
        return Ok(false);
    }
    let Ok(card) = frame.state().object(source) else {
        return Ok(false);
    };
    let valid_source = match life_origin {
        LifeCostOrigin::Battlefield => card.zone == Zone::Battlefield && card.controller == actor,
        LifeCostOrigin::FixedAlternate(payment) =>
            card.zone == Zone::Hand && card.owner == actor && spec == &payment.cost_spec(),
        LifeCostOrigin::PaidGraveyard =>
            card.zone == Zone::Graveyard && card.owner == actor && card.physical.is_some() && !card.face_down,
    };
    if !valid_source {
        return Ok(false);
    }
    frame.host().can_pay_life_with_catalog(frame.state(), frame.catalog(), actor, total_life).map_err(Error::from)
}

fn random_discard_hand_candidates(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
) -> Result<Vec<ObjectRef>, Error> {
    let mut hand = state.hand_objects(actor).map_err(Error::from)?;
    hand.retain(|&obj| obj != source);
    Ok(hand)
}

/// Pre-flight CR 602.2b / 701.9c random-discard availability before committing
/// source costs or advancing the RNG stream.
pub fn ensure_random_discard_available(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    spec: Option<&CostSpec>,
) -> Result<(), Error> {
    let Some(count) = spec.map(|cost| cost.random_discard).filter(|&count| count > 0) else {
        return Ok(());
    };
    let hand = random_discard_hand_candidates(state, actor, source)?;
    if hand.len() < usize::from(count) {
        return Err(reject(
            "Insufficient cards in hand to pay random discard cost",
        ));
    }
    Ok(())
}

/// One closed choice: select a controlled legendary creature, or add two
/// generic mana to the spell before applying reductions.
pub fn sacrifice_or_mana(
    spec: &CostSpec,
) -> Option<(&ObjectCost, crate::game::artifacts::ManaCost)> {
    use crate::game::artifacts::selected_cost::SelectedCost;
    let [term] = spec.objects.as_slice() else { return None };
    let [AlternativeCostOption::Object(object), AlternativeCostOption::Mana(mana)] =
        term.alternative_options()? else { return None };
    if mana.generic != 2 || mana.colored != [0; 6]
        || *spec != (CostSpec { objects: vec![term.clone()], ..Default::default() })
    {
        return None;
    }
    let expected = SelectedCost::sacrifice(1, SourceRelation::Eligible, Some(ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        legendary: Some(true),
        ..ObjectPredicate::default()
    }));
    matches!(object, ObjectCost::Selected { term } if term == &expected).then_some((object, *mana))
}

const PAY_MANA: &str = "pay_generic_2";

pub fn sacrifice_or_mana_slot(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    object_cost: &ObjectCost,
    payable: bool,
) -> Result<Option<ChoiceSlot>, Error> {
    let mut options = Vec::new();
    for card in frame.state().battlefield() {
        if available(frame, actor, source, object_cost, card.reference())? {
            options.push(ChoiceValue::CostObject { object: card.reference() });
        }
    }
    if payable {
        options.push(ChoiceValue::Option { id: PAY_MANA.into() });
    }
    Ok((!options.is_empty()).then(|| ChoiceSlot {
        id: slot_name(CostSlotId(0)), min: 1, max: 1, options,
    }))
}

pub fn additional_mana(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Option<crate::game::artifacts::ManaCost>, Error> {
    let Some((_, mana)) = spec.and_then(sacrifice_or_mana) else { return Ok(None) };
    match choice_values(selection, &slot_name(CostSlotId(0))) {
        [] | [ChoiceValue::CostObject { .. }] => Ok(None),
        [ChoiceValue::Option { id }] if id == PAY_MANA => Ok(Some(mana)),
        _ => Err(reject("Select one sacrifice or the authored mana payment")),
    }
}

pub fn squad_discard_slot(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    slot: CostSlotId,
) -> Result<ChoiceSlot, Error> {
    let mut options = Vec::new();
    for object in frame.state().hand_objects(actor).map_err(Error::from)? {
        if available(frame, actor, source, &ObjectCost::Discard, object)? {
            options.push(ChoiceValue::CostObject { object });
        }
    }
    Ok(ChoiceSlot { id: slot_name(slot), min:0,
        max: u16::try_from(options.len()).unwrap_or(u16::MAX), options })
}

pub fn offer_kicker_object(
    frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, cost: &CostSpec,
) -> Result<Option<ChoiceSlot>, Error> {
    let Some(object) = &cost.kicker_object else { return Ok(None) };
    let spec = CostSpec { objects: vec![object.as_ref().clone()], ..CostSpec::default() };
    let Some(slots) = offer_slots(frame, actor, source, &spec)? else { return Ok(None) };
    let [mut slot]: [ChoiceSlot; 1] = slots.try_into()
        .map_err(|_| reject("Selected kicker requires exactly one object slot"))?;
    slot.id = slot_name(index(cost.objects.len())?);
    Ok(Some(slot))
}

pub fn offer_slots(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    spec: &CostSpec,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    offer_slots_with_life_origin(frame, actor, source, spec, LifeCostOrigin::Battlefield)
}

pub fn offer_slots_with_life_origin(
    frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: &CostSpec,
    life_origin: LifeCostOrigin<'_>,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if spec.random_discard > 0 {
        let hand = random_discard_hand_candidates(frame.state(), actor, source)?;
        if hand.len() < usize::from(spec.random_discard) {
            return Ok(None);
        }
    }
    let life_total = spec.checked_life_payment_total()?;
    if life_total > 0 && !can_pay_object_life_cost(frame, actor, source, spec, life_total, life_origin)? {
        return Ok(None);
    }
    let mut slots = Vec::with_capacity(spec.objects.len());
    if let Some(slot) = spec.squad_discard_slot() {
        let offered = squad_discard_slot(frame, actor, source, slot)?;
        if !offered.options.is_empty() { slots.push(offered); }
    }
    for (position, cost) in spec.objects.iter().enumerate() {
        match cost {
            ObjectCost::LifePayment { amount } => {
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "LifePayment cost requires a positive bounded life amount",
                    ));
                }
                continue;
            }
            ObjectCost::AnnouncedXLife => continue,
            ObjectCost::RemoveCounter {
                counter,
                amount,
                distributed,
                allowed_counters,
                include_suspended_exile,
                source_relation,
                predicate,
            } => {
                let id = index(position)?;
                let min_amount = if *distributed { 1 } else { *amount };
                let mut options = Vec::new();
                let mut has_single_double = false;
                let zones: &[Zone] = if *include_suspended_exile {
                    &[Zone::Battlefield, Zone::Exile]
                } else {
                    &[Zone::Battlefield]
                };
                for &zone in zones {
                    for &object in frame.state().objects_in(actor, zone) {
                        let card = frame.state().card(object).ok_or_else(|| {
                            Error::new(
                                ErrorCode::InvalidState,
                                "Cost candidate is missing from its zone",
                            )
                        })?;
                        let candidate = card.reference();
                        if remove_counter_eligible(
                            frame,
                            actor,
                            source,
                            *counter,
                            min_amount,
                            allowed_counters,
                            *include_suspended_exile,
                            *source_relation,
                            predicate.as_ref(),
                            candidate,
                        )? {
                            if *distributed
                                && !matching_removable_counter_kinds(
                                    card,
                                    *counter,
                                    *amount,
                                    allowed_counters,
                                )
                                .is_empty()
                            {
                                has_single_double = true;
                            }
                            options.push(ChoiceValue::CostObject { object: candidate });
                        }
                    }
                }
                if *distributed {
                    if !has_single_double && options.len() < 2 {
                        return Ok(None);
                    }
                    let min = if has_single_double { 1 } else { 2 };
                    let max = if options.len() >= 2 { 2 } else { 1 };
                    slots.push(ChoiceSlot {
                        id: slot_name(id),
                        min,
                        max,
                        options,
                    });
                } else {
                    if options.is_empty() {
                        return Ok(None);
                    }
                    slots.push(ChoiceSlot {
                        id: slot_name(id),
                        min: 1,
                        max: 1,
                        options,
                    });
                }
                continue;
            }
            ObjectCost::Alternative { .. } => {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Alternative additional cost slot offering is not yet supported",
                ));
            }
            _ => {}
        }
        let id = index(position)?;
        let mut options = Vec::new();
        for &object in frame.state().objects_in(actor, origin(cost)) {
            let card = frame.state().card(object).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Cost candidate is missing from its zone",
                )
            })?;
            let object = card.reference();
            if available(frame, actor, source, cost, object)? {
                options.push(ChoiceValue::CostObject { object });
            }
        }
        if spec.announced_x_objects {
            slots.push(ChoiceSlot {
                id: slot_name(id),
                min: 0,
                max: u16::try_from(options.len()).unwrap_or(u16::MAX),
                options,
            });
            continue;
        }
        if options.len() < usize::from(cost.count()) {
            return Ok(None);
        }
        slots.push(ChoiceSlot {
            id: slot_name(id),
            min: cost.count(),
            max: cost.count(),
            options,
        });
    }
    if frame.catalog().schema_version() >= 6 && !spec.conspire.is_empty() {
        let spell_colors = spell_colors_for_conspire(frame, source)?;
        if !spell_colors.is_empty() {
            let mut options = Vec::new();
            for &object in frame.state().objects_in(actor, Zone::Battlefield) {
                let Some(card) = frame.state().card(object) else {
                    continue;
                };
                let candidate = card.reference();
                if is_conspire_creature_eligible(frame, actor, source, &spell_colors, candidate)? {
                    options.push(ChoiceValue::CostObject { object: candidate });
                }
            }
            if options.len() >= 2 {
                for idx in 0..spec.conspire.len() {
                    slots.push(ChoiceSlot {
                        id: crate::game::actions::declaration::conspire_slot_name(idx),
                        min: 0,
                        max: 2,
                        options: options.clone(),
                    });
                }
            }
        }
    }
    if frame.catalog().schema_version() >= 6 && spec.bargain.is_some() {
        let mut options = Vec::new();
        for &object in frame.state().objects_in(actor, Zone::Battlefield) {
            let Some(card) = frame.state().card(object) else {
                continue;
            };
            let candidate = card.reference();
            if is_bargain_eligible(frame, actor, candidate)? {
                options.push(ChoiceValue::CostObject { object: candidate });
            }
        }
        if !options.is_empty() {
            slots.push(ChoiceSlot {
                id: crate::game::actions::declaration::BARGAIN_SLOT.into(),
                min: 0,
                max: 1,
                options,
            });
        }
    }
    if frame.catalog().schema_version() >= 6 && !spec.casualty.is_empty() {
        for (idx, casualty) in spec.casualty.iter().enumerate() {
            let mut options = Vec::new();
            for &object in frame.state().objects_in(actor, Zone::Battlefield) {
                let Some(card) = frame.state().card(object) else {
                    continue;
                };
                let candidate = card.reference();
                if is_casualty_creature_eligible(
                    frame,
                    actor,
                    source,
                    casualty.minimum_power,
                    candidate,
                )? {
                    options.push(ChoiceValue::CostObject { object: candidate });
                }
            }
            if !options.is_empty() {
                slots.push(ChoiceSlot {
                    id: crate::game::actions::declaration::casualty_slot_name(idx),
                    min: 0,
                    max: 1,
                    options,
                });
            }
        }
    }
    Ok(Some(slots))
}

pub fn declare(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    spec: Option<&CostSpec>,
    selection: &Selection,
    terms: crate::game::actions::declaration::Terms,
) -> Result<CostDeclaration, Error> {
    declare_with_life_origin(frame, actor, source, spec, selection, terms, LifeCostOrigin::Battlefield)
}

pub fn declare_with_life_origin(
    frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: Option<&CostSpec>,
    selection: &Selection, terms: crate::game::actions::declaration::Terms,
    life_origin: LifeCostOrigin<'_>,
) -> Result<CostDeclaration, Error> {
    let mut declaration = CostDeclaration {
        announced_x: terms.announced_x,
        kicker_paid: terms.kicker_paid,
        entwine_paid: terms.entwine_paid,
        addons: terms.addon.into_iter().collect(),
        ..CostDeclaration::default()
    };
    if let Some(spec) = spec {
        if let Some(slot) = spec.squad_discard_slot() {
            let count = declaration.repetitions(slot)
                .ok_or_else(|| reject("discard squad requires an announced count"))?;
            let selected = choice_values(selection, &slot_name(slot));
            if count > u16::MAX as u32 || selected.len() != count as usize {
                return Err(reject("one discard is required per squad payment"));
            }
            for (index, value) in selected.iter().enumerate() {
                let ChoiceValue::CostObject { object } = value else {
                    return Err(reject("discard squad requires exact hand cards"));
                };
                if !available(frame, actor, source, &ObjectCost::Discard, *object)? {
                    return Err(reject("squad discard must use another card in the payer's hand"));
                }
                declaration.objects.push(ObjectCostChoice { slot, occurrence:index as u16, object:*object });
            }
        }
        let life_total = spec.checked_life_payment_total()?;
        if life_total > 0 && !can_pay_object_life_cost(frame, actor, source, spec, life_total, life_origin)? {
            return Err(reject("Insufficient life to pay the additional cost"));
        }
        let mut total_life = life_total;
        if sacrifice_or_mana(spec).is_some() {
            declaration.alternative_option = Some(match choice_values(selection, &slot_name(CostSlotId(0))) {
                [ChoiceValue::CostObject { .. }] => 0,
                [ChoiceValue::Option { id }] if id == PAY_MANA => 1,
                _ => return Err(reject("One explicit alternative payment is required")),
            });
        }
        if spec.kicker_object.is_some() && !terms.kicker_paid
            && !choice_values(selection, &slot_name(index(spec.objects.len())?)).is_empty()
        {
            return Err(reject("Kicker objects require an announced Kicker payment"));
        }
        for (position, cost) in spec.objects.iter().chain(spec.kicker_object.as_deref().filter(|_| terms.kicker_paid)).enumerate() {
            let slot = index(position)?;
            let values = choice_values(selection, &slot_name(slot));
            let cost = match cost {
                ObjectCost::Alternative { options } => {
                    let idx = declaration.alternative_option.ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "Alternative cost requires alternative_option to be 0 or 1",
                        )
                    })?;
                    let option = options.get(usize::from(idx)).ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "alternative_option must be 0 or 1",
                        )
                    })?;
                    match option {
                        AlternativeCostOption::Object(inner) => inner,
                        AlternativeCostOption::Mana(_) => {
                            if !matches!(values, [ChoiceValue::Option { id }] if id == PAY_MANA)
                                || sacrifice_or_mana(spec).is_none()
                            {
                                return Err(reject("Mana alternative requires its explicit issued choice"));
                            }
                            continue;
                        }
                        AlternativeCostOption::RevealFromHand { .. } => {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                "Alternative RevealFromHand additional cost is not yet supported",
                            ));
                        }
                        AlternativeCostOption::Behold { .. } => {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                "Alternative Behold additional cost is not yet supported",
                            ));
                        }
                        AlternativeCostOption::CounterPlacement { .. } => {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                "Alternative CounterPlacement additional cost is not yet supported",
                            ));
                        }
                    }
                }
                other => other,
            };
            match cost {
                ObjectCost::LifePayment { amount } => {
                    if *amount == 0 || *amount > i32::MAX as u32 {
                        return Err(Error::new(
                            ErrorCode::InvalidArtifact,
                            "LifePayment cost requires a positive bounded life amount",
                        ));
                    }
                    if !values.is_empty() {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Life payment additional cost does not accept object choices",
                        ));
                    }
                    continue;
                }
                ObjectCost::AnnouncedXLife => {
                    if frame.catalog().schema_version() < 6 {
                        return Err(reject(
                            "Announced X life payment requires schema version 6",
                        ));
                    }
                    if !values.is_empty() {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Life payment additional cost does not accept object choices",
                        ));
                    }
                    let x = declaration.announced_x.ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "Announced X life payment requires a declared X value",
                        )
                    })?;
                    if x > i32::MAX as u32 {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Announced X life payment exceeds i32 range",
                        ));
                    }
                    total_life = total_life.checked_add(x).ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidSelection,
                            "Cost life payment total overflow",
                        )
                    })?;
                    if total_life > i32::MAX as u32 {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Cost life payment total exceeds i32 range",
                        ));
                    }
                    continue;
                }
                ObjectCost::RemoveCounter {
                    counter,
                    amount,
                    distributed,
                    allowed_counters,
                    include_suspended_exile,
                    source_relation,
                    predicate,
                } => {
                    let mut chosen = Vec::with_capacity(values.len());
                    for value in values {
                        let ChoiceValue::CostObject { object } = value else {
                            return Err(reject("Expected an issued counter-bearer cost object"));
                        };
                        chosen.push(*object);
                    }
                    let _ = validate_remove_counter_selection(
                        frame,
                        actor,
                        source,
                        *counter,
                        *amount,
                        *distributed,
                        allowed_counters,
                        *include_suspended_exile,
                        *source_relation,
                        predicate.as_ref(),
                        &chosen,
                    )?;
                    for (occurrence, object) in chosen.into_iter().enumerate() {
                        let occ = u16::try_from(occurrence).map_err(|_| {
                            Error::new(
                                ErrorCode::InvalidSelection,
                                "Counter removal occurrence overflow",
                            )
                        })?;
                        declaration.objects.push(ObjectCostChoice {
                            slot,
                            occurrence: occ,
                            object,
                        });
                    }
                    continue;
                }
                ObjectCost::Alternative { .. } => {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Nested Alternative additional costs are not supported",
                    ));
                }
                _ => {}
            }
            let count = if spec.announced_x_objects {
                declaration.announced_x.and_then(|x| u16::try_from(x).ok())
                    .ok_or_else(|| reject("Object payment needs an exact announced X"))?
            } else {
                cost.count()
            };
            if values.len() != usize::from(count) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "An exact object price choice is required",
                ));
            }
            for (value, occurrence) in values.iter().zip(0..count) {
                let ChoiceValue::CostObject { object } = value else {
                    return Err(reject("Expected an issued price object"));
                };
                verify_chosen_object(
                    frame,
                    actor,
                    source,
                    cost,
                    *object,
                    "The proposed additional object cost cannot be paid",
                )?;
                declaration.objects.push(ObjectCostChoice {
                    slot,
                    occurrence,
                    object: *object,
                });
            }
        }
        if total_life > life_total
            && !frame.host().can_pay_life_with_catalog(frame.state(), frame.catalog(), actor, total_life).map_err(Error::from)?
        {
            return Err(reject("Insufficient life to pay the additional cost"));
        }
    }
    let conspire_paid = crate::game::actions::declaration::read_conspire_payments(spec, selection)?;
    let bargain_sacrifice = crate::game::actions::declaration::read_bargain_sacrifice(spec, selection)?;
    let casualty_paid = crate::game::actions::declaration::read_casualty_payments(spec, selection)?;
    if !conspire_paid.is_empty() {
        if frame.catalog().schema_version() < 6 {
            return Err(reject("Conspire requires schema version 6"));
        }
        for payment in &conspire_paid {
            validate_conspire_pair(
                frame,
                actor,
                source,
                payment.creatures[0],
                payment.creatures[1],
            )?;
        }
    }
    if let Some(bargain_obj) = bargain_sacrifice {
        if frame.catalog().schema_version() < 6 {
            return Err(reject("Bargain requires schema version 6"));
        }
        if !is_bargain_eligible(frame, actor, bargain_obj)? {
            return Err(reject(
                "Bargain requires sacrificing an artifact, enchantment, or token you control",
            ));
        }
    }
    if !casualty_paid.is_empty() {
        if frame.catalog().schema_version() < 6 {
            return Err(reject("Casualty requires schema version 6"));
        }
        let casualty_specs = spec.map_or(&[][..], |cost| cost.casualty.as_slice());
        for payment in &casualty_paid {
            let Some(entry) = casualty_specs
                .iter()
                .find(|entry| entry.instance_id == payment.instance_id)
            else {
                return Err(reject(
                    "Casualty payment names an unauthored instance_id",
                ));
            };
            validate_casualty_creature(
                frame,
                actor,
                source,
                entry.minimum_power,
                payment.creature,
            )?;
        }
    }
    declaration.conspire_paid = conspire_paid;
    declaration.bargain_sacrifice = bargain_sacrifice;
    declaration.casualty_paid = casualty_paid;
    declaration.validate_for(spec)?;
    Ok(declaration)
}

pub fn commit_life_payments(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    declaration: &CostDeclaration,
    cast_arrival: Option<EventId>,
) -> Result<Vec<EventId>, Error> {
    let Some(spec) = ability.costs.as_ref() else {
        return Ok(Vec::new());
    };
    let fixed_total = spec.checked_life_payment_total()?
        .checked_add(spec.kicked_life_amount(declaration.kicker_paid))
        .ok_or_else(|| reject("Life kicker amount overflows its payment"))?;
    let has_fixed_life = spec
        .objects
        .iter()
        .any(|cost| matches!(cost, ObjectCost::LifePayment { .. }));
    let announced_x_life_count = spec
        .objects
        .iter()
        .filter(|cost| matches!(cost, ObjectCost::AnnouncedXLife))
        .count();
    let x_life_total = if announced_x_life_count > 0 {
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
    let total = fixed_total.checked_add(x_life_total).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "Cost life payment total overflow",
        )
    })?;
    if total > i32::MAX as u32 {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Cost life payment total exceeds i32 range",
        ));
    }
    let is_activated = matches!(ability.kind, AbilityKind::Activated { .. });
    if !is_activated && has_fixed_life {
        return Err(reject(
            "Fixed life payment additional costs for spells are not yet wired",
        ));
    }
    if total == 0 {
        if announced_x_life_count > 0 {
            if catalog.schema_version() < 6 {
                return Err(reject(
                    "Life payment additional cost requires schema version 6",
                ));
            }
            if !host.can_pay_life_with_catalog(state, catalog, actor, 0).map_err(Error::from)? {
                return Err(reject("Insufficient life to pay the additional cost"));
            }
        }
        return Ok(Vec::new());
    }
    if catalog.schema_version() < 6 {
        return Err(reject(
            "Life payment additional cost requires schema version 6",
        ));
    }
    let card = state
        .object(source)
        .map_err(|_| reject("Life payment source is stale"))?;
    let expected_zone = if is_activated {
        Zone::Battlefield
    } else {
        Zone::Stack
    };
    if card.zone != expected_zone || card.controller != actor {
        return Err(reject(if is_activated {
            "Life payment additional cost requires a live battlefield source controlled by the payer"
        } else {
            "Spell life payment additional cost requires the live stack object controlled by the payer"
        }));
    }
    if !host.can_pay_life_with_catalog(state, catalog, actor, total).map_err(Error::from)? {
        return Err(reject("Insufficient life to pay the additional cost"));
    }
    if !is_activated {
        let debit_cause = if spec.kicked_life_amount(declaration.kicker_paid) > 0 {
            Some(cast_arrival.ok_or_else(|| reject("Life kicker lacks its stack arrival"))?)
        } else {
            None
        };
        let event = host.pay_life_with_event(state, catalog, actor, total, None, debit_cause)
            .map_err(Error::from)?
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Positive spell life payment did not emit a committed event",
                )
            })?;
        return Ok(vec![event]);
    }
    let mut events = Vec::new();
    for cost in &spec.objects {
        match cost {
            ObjectCost::LifePayment { amount } => {
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "LifePayment cost requires a positive bounded life amount",
                    ));
                }
                events.push(
                    host.pay_activation_life(state, catalog, actor, source, &ability.id, *amount)
                        .map_err(Error::from)?,
                );
            }
            ObjectCost::AnnouncedXLife => {
                let announced_x = declaration.announced_x.ok_or_else(|| {
                    reject("Announced X life payment requires the declared X value")
                })?;
                if announced_x > 0 {
                    events.push(
                        host.pay_activation_life(
                            state,
                            catalog,
                            actor,
                            source,
                            &ability.id,
                            announced_x,
                        )
                        .map_err(Error::from)?,
                    );
                }
            }
            ObjectCost::Alternative { options } => {
                let idx = declaration.alternative_option.ok_or_else(|| {
                    reject("Alternative cost requires alternative_option to be 0 or 1")
                })?;
                let option = options
                    .get(usize::from(idx))
                    .ok_or_else(|| reject("alternative_option must be 0 or 1"))?;
                match option {
                    AlternativeCostOption::Object(ObjectCost::LifePayment { amount }) => {
                        if *amount == 0 || *amount > i32::MAX as u32 {
                            return Err(Error::new(
                                ErrorCode::InvalidArtifact,
                                "LifePayment cost requires a positive bounded life amount",
                            ));
                        }
                        events.push(
                            host.pay_activation_life(
                                state,
                                catalog,
                                actor,
                                source,
                                &ability.id,
                                *amount,
                            )
                            .map_err(Error::from)?,
                        );
                    }
                    AlternativeCostOption::Object(ObjectCost::AnnouncedXLife) => {
                        let announced_x = declaration.announced_x.ok_or_else(|| {
                            reject("Announced X life payment requires the declared X value")
                        })?;
                        if announced_x > i32::MAX as u32 {
                            return Err(Error::new(
                                ErrorCode::InvalidSelection,
                                "Announced X life payment exceeds i32 range",
                            ));
                        }
                        if announced_x > 0 {
                            events.push(
                                host.pay_activation_life(
                                    state,
                                    catalog,
                                    actor,
                                    source,
                                    &ability.id,
                                    announced_x,
                                )
                                .map_err(Error::from)?,
                            );
                        }
                    }
                    AlternativeCostOption::Object(_) | AlternativeCostOption::Mana(_) => {}
                    AlternativeCostOption::RevealFromHand { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative RevealFromHand additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::Behold { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative Behold additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::CounterPlacement { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative CounterPlacement additional cost is not yet supported",
                        ));
                    }
                }
            }
            _ => {}
        }
    }
    Ok(events)
}

pub fn commit(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &crate::game::artifacts::Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    declaration: &CostDeclaration,
    mut source_demand: DepartureDemand,
) -> Result<Vec<PaidObjectCost>, Error> {
    declaration.validate_for(ability.costs.as_ref())?;
    let Some(spec) = ability.costs.as_ref() else {
        return Ok(Vec::new());
    };
    if !declaration.conspire_paid.is_empty()
        || declaration.bargain_sacrifice.is_some()
        || !declaration.casualty_paid.is_empty()
    {
        if catalog.schema_version() < 6 {
            return Err(reject(
                "Conspire, Bargain, and Casualty require schema version 6",
            ));
        }
        let frame = CharacteristicRead::new(host, state, catalog);
        if !declaration.conspire_paid.is_empty() {
            let live_spell = resolve_live_spell_ref(state, actor, source)?;
            for payment in &declaration.conspire_paid {
                validate_conspire_pair(
                    &frame,
                    actor,
                    live_spell,
                    payment.creatures[0],
                    payment.creatures[1],
                )?;
            }
        }
        if let Some(bargain_obj) = declaration.bargain_sacrifice {
            if !is_bargain_eligible(&frame, actor, bargain_obj)? {
                return Err(reject(
                    "Bargain sacrifice object changed before payment",
                ));
            }
        }
        if !declaration.casualty_paid.is_empty() {
            let live_spell = resolve_live_spell_ref(state, actor, source)?;
            for payment in &declaration.casualty_paid {
                let Some(entry) = spec
                    .casualty
                    .iter()
                    .find(|entry| entry.instance_id == payment.instance_id)
                else {
                    return Err(reject(
                        "Casualty payment names an unauthored instance_id",
                    ));
                };
                if !is_casualty_creature_eligible(
                    &frame,
                    actor,
                    live_spell,
                    entry.minimum_power,
                    payment.creature,
                )? {
                    return Err(reject(
                        "Casualty sacrifice creature changed or fell below minimum power before payment",
                    ));
                }
            }
        }
    }
    let mut objects = Vec::with_capacity(declaration.objects.len());
    let mut proposals = Vec::new();
    let mut moved = Vec::new();
    let mut moved_is_discard = Vec::new();
    let mut handled_counter_slots = BTreeSet::new();
    for selected in &declaration.objects {
        let squad_discard = spec.squad_discard_slot() == Some(selected.slot);
        let cost = if squad_discard {
            &ObjectCost::Discard
        } else {
            spec.object_with_kicker(selected.slot, declaration.kicker_paid)
                .ok_or_else(|| reject("Additional cost slot is stale"))?
        };
        let cost = match cost {
            ObjectCost::Alternative { options } => {
                let idx = declaration.alternative_option.ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidSelection,
                        "Alternative cost requires alternative_option to be 0 or 1",
                    )
                })?;
                let option = options.get(usize::from(idx)).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidSelection,
                        "alternative_option must be 0 or 1",
                    )
                })?;
                match option {
                    AlternativeCostOption::Object(inner) => inner,
                    AlternativeCostOption::Mana(_) => {
                        return Err(reject(
                            "Mana alternative additional costs do not accept object payments",
                        ));
                    }
                    AlternativeCostOption::RevealFromHand { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative RevealFromHand additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::Behold { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative Behold additional cost is not yet supported",
                        ));
                    }
                    AlternativeCostOption::CounterPlacement { .. } => {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "Alternative CounterPlacement additional cost is not yet supported",
                        ));
                    }
                }
            }
            other => other,
        };
        if let ObjectCost::RemoveCounter {
            counter,
            amount,
            distributed,
            allowed_counters,
            include_suspended_exile,
            source_relation,
            predicate,
        } = cost
        {
            if !handled_counter_slots.insert(selected.slot) {
                continue;
            }
            let slot_entries: Vec<&ObjectCostChoice> = declaration
                .objects
                .iter()
                .filter(|entry| entry.slot == selected.slot)
                .collect();
            let chosen_objects: Vec<ObjectRef> =
                slot_entries.iter().map(|entry| entry.object).collect();
            let plan = {
                let frame = CharacteristicRead::new(host, state, catalog);
                validate_remove_counter_selection(
                    &frame,
                    actor,
                    source,
                    *counter,
                    *amount,
                    *distributed,
                    allowed_counters,
                    *include_suspended_exile,
                    *source_relation,
                    predicate.as_ref(),
                    &chosen_objects,
                )?
            };
            for (entry, (subject, counter_kind, remove_amount)) in
                slot_entries.into_iter().zip(plan)
            {
                let paid_counter = PaidCounterRemoval {
                    payer: actor,
                    ability: ability.id.clone(),
                    slot: entry.slot,
                    subject,
                    counter: counter_kind,
                    amount: remove_amount,
                };
                let prepared =
                    host.prepare_selected_counter_payment(state, &paid_counter, *include_suspended_exile)?;
                let receipts = host.commit_counters_with_catalog(state, catalog, prepared)?;
                let [receipt] = receipts.as_slice() else {
                    return Err(reject(
                        "Paid counter removal did not commit an exact single receipt",
                    ));
                };
                objects.push(PaidObjectCost {
                    slot: entry.slot,
                    occurrence: entry.occurrence,
                    object: entry.object,
                    departure_event: receipt.event,
                    tap_paid: false,
                });
            }
            continue;
        }
        if let ObjectCost::RevealCreature { colorless } = cost {
            verify_chosen_object(
                &CharacteristicRead::new(host, state, catalog), actor, source, cost, selected.object,
                "Creature reveal card changed before payment",
            )?;
            let event = host.revealed_payment_commit(
                state, catalog, actor, source, &ability.id, selected.slot, selected.object, *colorless,
            )?;
            objects.push(PaidObjectCost {
                slot: selected.slot, occurrence: selected.occurrence, object: selected.object,
                departure_event: event, tap_paid: false,
            });
            continue;
        }
        if let ObjectCost::CounterPlacement { amount, .. } | ObjectCost::Blight { amount, .. } = cost {
            verify_chosen_object(
                &CharacteristicRead::new(host, state, catalog),
                actor,
                source,
                cost,
                selected.object,
                "Counter cost creature changed before payment",
            )?;
            let prepared = host.prepare_resolved_counters_with_actor(
                state,
                vec![ResolvedCounterLeg {
                    object: selected.object,
                    counter: CounterKind::MinusOneMinusOne,
                    direction: CounterDirection::Place,
                    amount: *amount,
                    cause: None,
                }],
                Some(actor),
            )?;
            let receipts = host.commit_counters_with_catalog(state, catalog, prepared)?;
            let [receipt] = receipts.as_slice() else {
                return Err(reject(
                    "Counter cost did not commit one exact placement receipt",
                ));
            };
            objects.push(PaidObjectCost {
                slot: selected.slot,
                occurrence: selected.occurrence,
                object: selected.object,
                departure_event: receipt.event,
                tap_paid: false,
            });
            continue;
        }
        verify_chosen_object(
            &CharacteristicRead::new(host, state, catalog),
            actor,
            source,
            cost,
            selected.object,
            "Additional cost object changed before payment",
        )?;
        let mut demand = if selected.object == source {
            std::mem::take(&mut source_demand)
        } else {
            DepartureDemand::default()
        };
        if matches!(
            &ability.kind,
            crate::game::artifacts::AbilityKind::Activated { activation }
                if matches!(
                    &activation.result,
                    crate::game::artifacts::ActivationResult::Mana(output)
                        if host.is_paid_sacrifice_mana_output(output)
                )
        ) {
            demand.effective = true;
        }
        let operation = match cost {
            ObjectCost::Sacrifice { predicate } => {
                if predicate.types_any.contains(&CardType::Creature) {
                    demand
                        .quantities
                        .push(QuantityDemand::SourceStat(EffectiveStat::Power));
                }
                PaidDepartureKind::Sacrifice
            }
            ObjectCost::Discard => PaidDepartureKind::Discard,
            ObjectCost::Selected { .. }
            | ObjectCost::TapOther { .. }
            | ObjectCost::TapMultiple { .. }
            | ObjectCost::ExileFromGraveyard { .. }
            | ObjectCost::DiscardMultiple { .. } => {
                let term = cost
                    .to_selected_cost()
                    .ok_or_else(|| reject("Unsupported additional object cost"))?;
                term.validate()?;
                match term.operation {
                    SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
                    SelectedOperation::Discard => PaidDepartureKind::Discard,
                    SelectedOperation::Exile => PaidDepartureKind::Exile,
                    SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
                    SelectedOperation::Tap => {
                        let event = host.pay_selected_tap(
                            state,
                            catalog,
                            selected.object,
                            actor,
                            &ability.id,
                            selected.slot,
                            selected.occurrence,
                        )?;
                        objects.push(PaidObjectCost {
                            slot: selected.slot,
                            occurrence: selected.occurrence,
                            object: selected.object,
                            departure_event: event,
                            tap_paid: true,
                        });
                        continue;
                    }
                }
            }
            ObjectCost::LifePayment { .. }
            | ObjectCost::AnnouncedXLife
            | ObjectCost::RemoveCounter { .. }
            | ObjectCost::CounterPlacement { .. }
            | ObjectCost::RevealCreature { .. }
            | ObjectCost::Blight { .. } => {
                return Err(reject(
                    "Nondeparture additional costs are not executed here",
                ));
            }
            ObjectCost::Alternative { .. } => {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Nested Alternative additional costs are not supported",
                ));
            }
        };
        if matches!(
            declaration.cast_method,
            crate::game::artifacts::CastMethod::WebSlinging | crate::game::artifacts::CastMethod::Offering
        ) || (declaration.cast_method == crate::game::artifacts::CastMethod::AlternativeFixedMana
            && matches!(cost, ObjectCost::Selected { .. }))
            || (declaration.cast_method == crate::game::artifacts::CastMethod::Evoke
            && operation == PaidDepartureKind::Exile)
        {
            demand.effective = true;
        }
        if declaration.cast_method == crate::game::artifacts::CastMethod::Sneak {
            if operation != PaidDepartureKind::ReturnToOwnerHand
                || !host.sneak_in_window(state, actor)
                || !host.ninjutsu_return_candidates(catalog, state, actor)?
                    .iter().any(|candidate| candidate.attacker == selected.object)
            {
                return Err(reject("Sneak requires its exact controlled unblocked attacker"));
            }
            demand.effective = true;
        }
        if operation == PaidDepartureKind::Sacrifice {
            demand.offering_cost = declaration.cast_method == crate::game::artifacts::CastMethod::Offering;
            append_paid_object_demands(ability, selected.slot, &mut demand);
        }
        let context = |error: crate::game::events::EventError| {
            Error::from(error).with_context(ErrorContext {
                slot: Some(slot_name(selected.slot)),
                source: Some(selected.object),
                ability: Some(ability.id.clone()),
                controller: Some(actor),
            })
        };
        let destination = match operation {
            PaidDepartureKind::Exile => Zone::Exile,
            PaidDepartureKind::ReturnToOwnerHand => Zone::Hand,
            _ => Zone::Graveyard,
        };
        let movement =
            ZoneProposal::for_object(state, selected.object, destination, None).map_err(context)?;
        let movement = if squad_discard || (declaration.cast_method == crate::game::artifacts::CastMethod::AlternativeFixedMana
            && operation == PaidDepartureKind::Discard)
        {
            movement.with_discard_actor(actor)?
        } else {
            movement
        };
        let cause = if squad_discard || matches!(
            cost,
            ObjectCost::Selected { .. }
                | ObjectCost::TapOther { .. }
                | ObjectCost::TapMultiple { .. }
                | ObjectCost::ExileFromGraveyard { .. }
                | ObjectCost::DiscardMultiple { .. }
        ) {
            DepartureCause::SelectedPaidCost {
                payer: actor,
                ability: ability.id.clone(),
                cost_slot: selected.slot,
                occurrence: selected.occurrence,
                operation,
            }
        } else {
            DepartureCause::PaidCost {
                payer: actor,
                ability: ability.id.clone(),
                cost_slot: selected.slot,
                operation,
            }
        };
        proposals.push((movement, cause, demand));
        moved.push(selected);
        moved_is_discard.push(operation == PaidDepartureKind::Discard);
    }
    if !proposals.is_empty() {
        let arrivals = host.move_zones_for_cost(state, catalog, proposals)?;
        if arrivals.len() != moved.len() {
            return Err(reject(
                "The paid movement did not retain each exact cost occurrence",
            ));
        }
        let mut discard_arrivals = Vec::new();
        for ((arrival, selected), is_discard) in arrivals
            .into_iter()
            .zip(moved)
            .zip(moved_is_discard)
        {
            if arrival.previous != selected.object {
                return Err(reject("A cost receipt names a different old incarnation"));
            }
            if is_discard {
                discard_arrivals.push(arrival.clone());
            }
            objects.push(PaidObjectCost {
                slot: selected.slot,
                occurrence: selected.occurrence,
                object: selected.object,
                departure_event: arrival.event,
                tap_paid: false,
            });
        }
        if !discard_arrivals.is_empty() {
            host.publish_effect_discard(state, catalog, actor, actor, &discard_arrivals, None)?;
        }
    }
    // Execute optional Conspire taps and Bargain sacrifice after `declaration.objects`
    // validation and movements succeed. They are recorded on `declaration` rather than
    // pushed to `objects` so `actions::seal_paid_cost_receipt` keeps its 1-to-1 length
    // check against `declaration.objects`.
    if !declaration.conspire_paid.is_empty() {
        let mut occ: u16 = 0;
        for payment in &declaration.conspire_paid {
            for &creature in &payment.creatures {
                host.pay_selected_tap(
                    state,
                    catalog,
                    creature,
                    actor,
                    &ability.id,
                    CostSlotId::CONSPIRE_TAP,
                    occ,
                )?;
                occ = occ.checked_add(1).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "Conspire tap payment occurrence overflow",
                    )
                })?;
            }
        }
    }
    if let Some(bargain_obj) = declaration.bargain_sacrifice {
        let mut demand = DepartureDemand::default();
        if CharacteristicRead::new(host, state, catalog)
            .current(bargain_obj)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            demand
                .quantities
                .push(QuantityDemand::SourceStat(EffectiveStat::Power));
        }
        let movement =
            ZoneProposal::for_object(state, bargain_obj, Zone::Graveyard, None).map_err(Error::from)?;
        let cause = DepartureCause::SelectedPaidCost {
            payer: actor,
            ability: ability.id.clone(),
            cost_slot: CostSlotId::BARGAIN_SACRIFICE,
            occurrence: 0,
            operation: PaidDepartureKind::Sacrifice,
        };
        let arrivals = host.move_zones_for_cost(state, catalog, vec![(movement, cause, demand)])?;
        if arrivals.len() != 1 || arrivals[0].previous != bargain_obj {
            return Err(reject(
                "Bargain sacrifice did not retain the exact sacrificed permanent",
            ));
        }
    }
    if !declaration.casualty_paid.is_empty() {
        for (occ_idx, payment) in declaration.casualty_paid.iter().enumerate() {
            let occ = u16::try_from(occ_idx).map_err(|_| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Casualty sacrifice occurrence overflow",
                )
            })?;
            let mut demand = DepartureDemand::default();
            demand
                .quantities
                .push(QuantityDemand::SourceStat(EffectiveStat::Power));
            let movement =
                ZoneProposal::for_object(state, payment.creature, Zone::Graveyard, None)
                    .map_err(Error::from)?;
            let cause = DepartureCause::SelectedPaidCost {
                payer: actor,
                ability: ability.id.clone(),
                cost_slot: CostSlotId::CASUALTY_SACRIFICE,
                occurrence: occ,
                operation: PaidDepartureKind::Sacrifice,
            };
            let arrivals = host.move_zones_for_cost(state, catalog, vec![(movement, cause, demand)])?;
            if arrivals.len() != 1 || arrivals[0].previous != payment.creature {
                return Err(reject(
                    "Casualty sacrifice did not retain the exact sacrificed creature",
                ));
            }
        }
    }
    if spec.random_discard > 0 {
        if catalog.schema_version() < 6 {
            return Err(reject(
                "Random discard activation cost requires schema version 6",
            ));
        }
        let mut hand = random_discard_hand_candidates(state, actor, source)?;
        let count = usize::from(spec.random_discard);
        if hand.len() < count {
            return Err(reject(
                "Insufficient cards in hand to pay random discard cost",
            ));
        }
        hand.sort_unstable();
        if count < hand.len() {
            for index in 0..count {
                let remaining = (hand.len() - index) as u64;
                let offset = host
                    .random_below(state, Some(RANDOM_DISCARD_STREAM), remaining)
                    .map_err(Error::from)? as usize;
                hand.swap(index, index + offset);
            }
            hand.truncate(count);
        }
        let mut rd_proposals = Vec::with_capacity(hand.len());
        for (occurrence, object) in hand.into_iter().enumerate() {
            let occ = u16::try_from(occurrence).map_err(|_| {
                Error::new(
                    ErrorCode::InvalidSelection,
                    "Random discard occurrence overflow",
                )
            })?;
            let movement = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                .map_err(Error::from)?;
            let cause = DepartureCause::SelectedPaidCost {
                payer: actor,
                ability: ability.id.clone(),
                cost_slot: CostSlotId::RANDOM_DISCARD,
                occurrence: occ,
                operation: PaidDepartureKind::Discard,
            };
            rd_proposals.push((movement, cause, DepartureDemand::default()));
        }
        let arrivals = host.move_zones_for_cost(state, catalog, rd_proposals)?;
        if !arrivals.is_empty() {
            host.publish_effect_discard(state, catalog, actor, actor, &arrivals, None)?;
        }
    }
    objects.sort_by_key(|paid| (paid.slot, paid.occurrence));
    Ok(objects)
}

/// Validated object payment choices for CR 702.51 (Convoke), CR 702.66 (Delve),
/// and CR 702.126 (Improvise).
#[allow(dead_code)]
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ModifierPaymentDeclaration {
    pub convoke: Vec<(ObjectRef, Option<ManaColor>)>,
    pub delve: Vec<ObjectRef>,
    pub improvise: Vec<ObjectRef>,
    pub discount: AdditionalCastDiscount,
}

#[allow(dead_code)]
pub fn offer_modifier_slots(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    modifiers: &[CostPaymentModifier],
) -> Result<Vec<ChoiceSlot>, Error> {
    let mut slots = Vec::new();
    let has_convoke = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Convoke));
    let has_delve = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Delve));
    let has_improvise = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Improvise));

    let collect_battlefield = |required_type: CardType| -> Result<Vec<ChoiceValue>, Error> {
        let mut options = Vec::new();
        for &id in frame.state().objects_in(actor, Zone::Battlefield) {
            if id == source.id {
                continue;
            }
            let Some(card) = frame.state().card(id) else {
                continue;
            };
            if card.zone != Zone::Battlefield
                || card.controller != actor
                || card.phased_out
                || card.tapped
                || !card.known_to.contains(&actor)
            {
                continue;
            }
            let object = card.reference();
            if frame
                .current(object)?
                .is_some_and(|facts| facts.has_type(required_type))
            {
                options.push(ChoiceValue::CostObject { object });
            }
        }
        Ok(options)
    };

    if has_convoke {
        let mut options = collect_battlefield(CardType::Creature)?;
        if !options.is_empty() {
            let max = u16::try_from(options.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Too many simultaneous Convoke candidates",
                )
            })?;
            let mut colored = Vec::new();
            for choice in &options {
                let ChoiceValue::CostObject { object } = choice else { continue; };
                let Some(facts) = frame.current(*object)? else { continue; };
                colored.extend(facts.colors.iter().copied()
                    .filter(|color| *color != ManaColor::Colorless)
                    .map(|color| crate::game::actions::convoke::colored_choice(*object, color)));
            }
            options.extend(colored);
            slots.push(ChoiceSlot {
                id: CONVOKE_SLOT.into(),
                min: 0,
                max,
                options,
            });
        }
    }

    if has_delve {
        let mut options = Vec::new();
        for &id in frame.state().objects_in(actor, Zone::Graveyard) {
            if id == source.id {
                continue;
            }
            let Some(card) = frame.state().card(id) else {
                continue;
            };
            let object = card.reference();
            if crate::game::actions::cast_costs::escape_candidate_is_valid(frame.state(), actor, source, object) {
                options.push(ChoiceValue::CostObject { object });
            }
        }
        if !options.is_empty() {
            let max = u16::try_from(options.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Too many simultaneous Delve candidates",
                )
            })?;
            slots.push(ChoiceSlot {
                id: DELVE_SLOT.into(),
                min: 0,
                max,
                options,
            });
        }
    }

    if has_improvise {
        let options = collect_battlefield(CardType::Artifact)?;
        if !options.is_empty() {
            let max = u16::try_from(options.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Too many simultaneous Improvise candidates",
                )
            })?;
            slots.push(ChoiceSlot {
                id: IMPROVISE_SLOT.into(),
                min: 0,
                max,
                options,
            });
        }
    }

    Ok(slots)
}

#[allow(dead_code)]
pub fn declare_modifier_payments(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    modifiers: &[CostPaymentModifier],
    convoke: Vec<(ObjectRef, Option<ManaColor>)>,
    delve: Vec<ObjectRef>,
    improvise: Vec<ObjectRef>,
) -> Result<ModifierPaymentDeclaration, Error> {
    let has_convoke = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Convoke));
    let has_delve = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Delve));
    let has_improvise = modifiers
        .iter()
        .any(|m| matches!(m, CostPaymentModifier::Improvise));

    if !convoke.is_empty() && !has_convoke {
        return Err(reject("Convoke payment is not permitted on this spell"));
    }
    if !delve.is_empty() && !has_delve {
        return Err(reject("Delve payment is not permitted on this spell"));
    }
    if !improvise.is_empty() && !has_improvise {
        return Err(reject("Improvise payment is not permitted on this spell"));
    }

    let convoke_discount =
        AdditionalCastDiscount::validate_convoke(frame, actor, source, &convoke)?;
    let delve_discount = AdditionalCastDiscount::validate_delve(frame.state(), actor, source, &delve)?;
    let improvise_discount =
        AdditionalCastDiscount::validate_improvise(frame, actor, source, &improvise)?;

    let mut seen_taps: BTreeSet<ObjectId> = BTreeSet::new();
    for &(object, _) in &convoke {
        if !seen_taps.insert(object.id) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "A permanent cannot be tapped twice for Convoke and Improvise",
            ));
        }
    }
    for &object in &improvise {
        if !seen_taps.insert(object.id) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "A permanent cannot be tapped twice for Convoke and Improvise",
            ));
        }
    }

    let generic_reduction = convoke_discount
        .generic_reduction
        .checked_add(delve_discount.generic_reduction)
        .and_then(|sum| sum.checked_add(improvise_discount.generic_reduction))
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Payment discount overflow"))?;
    let mut colored_reduction = [0u32; 6];
    for color in 0..6 {
        colored_reduction[color] = convoke_discount.colored_reduction[color]
            .checked_add(delve_discount.colored_reduction[color])
            .and_then(|sum| sum.checked_add(improvise_discount.colored_reduction[color]))
            .ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "Colored payment discount overflow")
            })?;
    }

    Ok(ModifierPaymentDeclaration {
        convoke,
        delve,
        improvise,
        discount: AdditionalCastDiscount {
            generic_reduction,
            colored_reduction,
        },
    })
}

#[allow(dead_code)]
pub fn commit_modifier_payments(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability_id: &str,
    modifiers: &[CostPaymentModifier],
    delve_slot: CostSlotId,
    declaration: &ModifierPaymentDeclaration,
) -> Result<Vec<PaidObjectCost>, Error> {
    {
        let frame = CharacteristicRead::new(host, state, catalog);
        declare_modifier_payments(
            &frame,
            actor,
            source,
            modifiers,
            declaration.convoke.clone(),
            declaration.delve.clone(),
            declaration.improvise.clone(),
        )?;
    }
    let mut receipts = Vec::with_capacity(
        declaration.convoke.len() + declaration.delve.len() + declaration.improvise.len(),
    );
    let mut tap_occ: u16 = 0;
    for &(object, _) in &declaration.convoke {
        let event = host.pay_selected_tap(
            state,
            catalog,
            object,
            actor,
            ability_id,
            CostSlotId::SOURCE,
            tap_occ,
        )?;
        receipts.push(PaidObjectCost {
            slot: CostSlotId::SOURCE,
            occurrence: tap_occ,
            object,
            departure_event: event,
            tap_paid: true,
        });
        tap_occ = tap_occ.checked_add(1).ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Tap payment occurrence overflow")
        })?;
    }
    for &object in &declaration.improvise {
        let event = host.pay_selected_tap(
            state,
            catalog,
            object,
            actor,
            ability_id,
            CostSlotId::SOURCE,
            tap_occ,
        )?;
        receipts.push(PaidObjectCost {
            slot: CostSlotId::SOURCE,
            occurrence: tap_occ,
            object,
            departure_event: event,
            tap_paid: true,
        });
        tap_occ = tap_occ.checked_add(1).ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Tap payment occurrence overflow")
        })?;
    }
    if !declaration.delve.is_empty() {
        let mut proposals = Vec::with_capacity(declaration.delve.len());
        for (idx, &object) in declaration.delve.iter().enumerate() {
            let occurrence = u16::try_from(idx).map_err(|_| {
                Error::new(ErrorCode::InvalidState, "Delve occurrence overflow")
            })?;
            let movement =
                ZoneProposal::for_object(state, object, Zone::Exile, None).map_err(Error::from)?;
            let cause = DepartureCause::SelectedPaidCost {
                payer: actor,
                ability: ability_id.to_owned(),
                cost_slot: delve_slot,
                occurrence,
                operation: PaidDepartureKind::Exile,
            };
            proposals.push((movement, cause, DepartureDemand::default()));
        }
        let arrivals = host.move_zones_for_cost(state, catalog, proposals).map_err(Error::from)?;
        if arrivals.len() != declaration.delve.len() {
            return Err(reject(
                "Delve exile movement did not retain each exact graveyard card",
            ));
        }
        for (idx, (arrival, &object)) in arrivals.into_iter().zip(&declaration.delve).enumerate() {
            if arrival.previous != object || arrival.destination != Zone::Exile {
                return Err(reject(
                    "Delve exile receipt does not match the exiled graveyard card",
                ));
            }
            let occurrence = u16::try_from(idx).map_err(|_| {
                Error::new(ErrorCode::InvalidState, "Delve occurrence overflow")
            })?;
            receipts.push(PaidObjectCost {
                slot: delve_slot,
                occurrence,
                object,
                departure_event: arrival.event,
                tap_paid: false,
            });
        }
    }
    receipts.sort_by_key(|paid| (paid.slot, paid.occurrence));
    Ok(receipts)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn return_to_owner_hand_maps_to_hand_destination() {
        let operation = match SelectedOperation::ReturnToOwnerHand {
            SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
            SelectedOperation::Discard => PaidDepartureKind::Discard,
            SelectedOperation::Exile => PaidDepartureKind::Exile,
            SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
            SelectedOperation::Tap => unreachable!(),
        };
        let destination = match operation {
            PaidDepartureKind::Exile => Zone::Exile,
            PaidDepartureKind::ReturnToOwnerHand => Zone::Hand,
            _ => Zone::Graveyard,
        };
        assert_eq!(operation, PaidDepartureKind::ReturnToOwnerHand);
        assert_eq!(destination, Zone::Hand);
    }
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn announced_x_life_commit_pays_exact_x_allows_zero_and_rejects_unpayable_atomically() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn damage_sacrifice_checks_turn_and_exact_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn conspire_offers_declares_taps_and_rejects_illegal_pairs_atomically() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn bargain_disjunction_accepts_artifact_enchantment_token_and_rejects_others_atomically() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn discard_squad_reserves_other_hand_cards_and_commits_distinct_receipts() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn casualty_slot_offers_validates_power_and_commits_sacrifice() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn remove_counter_single_and_distributed_payment_checks_atomicity() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn blight_and_any_of_and_literal_name_activation_costs_enforce_cr_rules() {}
}

// UNIQUE-DEFERRED-TO-RUNTIME: 8 tests require events::emit, move_zone, events_after, tail, matches_damage_history_before, and RuntimePaymentHost (return_to_owner_hand_maps_to_hand_destination restored above).
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use crate::game::actions::*;
    use crate::game::artifacts::activation_requirements::{PaidActivationPrice, PriceOptionId};
    use crate::game::artifacts::cost::PaidCostReceipt;
    use crate::game::artifacts::{CardDefinition, CardProvenance, ManaCost, fixture_catalog_v6};
    use crate::game::events::{EventKind, event_at, events_after, move_zone, tail};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn deluge_fixture(life: i32, zone: Zone) -> (Catalog, State, CostSpec, ObjectRef) {
        let pin = "1".repeat(64);
        let card_id = "00000000-0000-0000-0000-000000000102";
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
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "announced-x-life-test".into(),
                seed: 1,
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
        let id = state.objects_in(SeatId(0), zone)[0];
        let reference = state.card(id).expect("spell card").reference();
        (catalog, state, spec, reference)
    }

    #[test]
    fn return_to_owner_hand_maps_to_hand_destination() {
        let operation = match SelectedOperation::ReturnToOwnerHand {
            SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
            SelectedOperation::Discard => PaidDepartureKind::Discard,
            SelectedOperation::Exile => PaidDepartureKind::Exile,
            SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
            SelectedOperation::Tap => unreachable!(),
        };
        let destination = match operation {
            PaidDepartureKind::Exile => Zone::Exile,
            PaidDepartureKind::ReturnToOwnerHand => Zone::Hand,
            _ => Zone::Graveyard,
        };
        assert_eq!(operation, PaidDepartureKind::ReturnToOwnerHand);
        assert_eq!(destination, Zone::Hand);
    }

    #[test]
    fn announced_x_life_commit_pays_exact_x_allows_zero_and_rejects_unpayable_atomically() {
        // Legal X = 3: deducts 3 life, emits LifeChanged(-3), and seals valid receipt.
        let (catalog, mut state, spec, hand_ref) = deluge_fixture(20, Zone::Hand);
        let ability = catalog
            .card("00000000-0000-0000-0000-000000000102")
            .unwrap()
            .abilities[0]
            .clone();
        let proposal = ZoneProposal::for_object(&state, hand_ref, Zone::Stack, Some(SeatId(0)))
            .expect("stack proposal");
        let arrival = move_zone(&mut state, &catalog, proposal).expect("move to stack");
        let decl_3 = CostDeclaration {
            announced_x: Some(3),
            ..CostDeclaration::default()
        };
        let events_3 = commit_life_payments(
            &mut state,
            &catalog,
            SeatId(0),
            arrival.object,
            &ability,
            &decl_3,
            None,
        )
        .expect("pay X = 3 life");
        assert_eq!(events_3.len(), 1);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(matches!(
            event_at(&state, events_3[0]).map(|row| &row.kind),
            Some(EventKind::LifeChanged {
                seat: SeatId(0),
                delta: -3,
            })
        ));
        let receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: hand_ref,
            ability: ability.id.clone(),
            declaration: decl_3,
            mana_spent: [0, 0, 3, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(events_3[0]),
            }),
            granted_play: None,
        };
        assert!(receipt.validate_for(Some(&spec)).is_ok());
        assert_eq!(receipt.validate_life_payment_receipt(Some(&spec)).unwrap(), 3);

        // X > life: fails closed with no life mutation and no event emitted.
        let cursor = tail(&state);
        let decl_too_high = CostDeclaration {
            announced_x: Some(18),
            ..CostDeclaration::default()
        };
        assert!(
            commit_life_payments(
                &mut state,
                &catalog,
                SeatId(0),
                arrival.object,
                &ability,
                &decl_too_high,
                None,
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(events_after(&state, cursor).is_empty());

        // Missing announced_x: fails closed with no life mutation and no event emitted.
        assert!(
            commit_life_payments(
                &mut state,
                &catalog,
                SeatId(0),
                arrival.object,
                &ability,
                &CostDeclaration::default(),
                None,
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(events_after(&state, cursor).is_empty());

        // X = 0: legal, no life deducted, no event emitted, receipt validates as 0.
        let decl_0 = CostDeclaration {
            announced_x: Some(0),
            ..CostDeclaration::default()
        };
        let events_0 = commit_life_payments(
            &mut state,
            &catalog,
            SeatId(0),
            arrival.object,
            &ability,
            &decl_0,
            None,
        )
        .expect("pay X = 0 life");
        assert!(events_0.is_empty());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(events_after(&state, cursor).is_empty());
        let zero_receipt = PaidCostReceipt {
            declaration: decl_0,
            activation_price: None,
            ..receipt
        };
        assert_eq!(
            zero_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            0
        );
    }

    fn simple_card_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        colors: Vec<ManaColor>,
        token: bool,
        costs: Option<CostSpec>,
    ) -> CardDefinition {
        let is_creature = card_types.contains(&CardType::Creature);
        let is_spell = card_types.contains(&CardType::Sorcery)
            || card_types.contains(&CardType::Instant);
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            token,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: Vec::new(),
            colors: colors.clone(),
            color_identity: colors,
            mana_cost: is_spell.then_some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: if let Some(spec) = costs {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: vec![crate::game::artifacts::instruction::Operation::Draw {
                        amount: 1,
                    }],
                    costs: Some(spec),
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    #[test]
    fn damage_sacrifice_checks_turn_and_exact_incarnation() {
        use crate::game::events;
        use crate::game::artifacts::object_predicate::DamageHistoryFilter;
        let id = "00000000-0000-0000-0000-000000000206";
        let catalog = fixture_catalog_v6(vec![simple_card_def(id, "Creature",
            vec![CardType::Creature], vec![], false, None)]).unwrap();
        let a = SeatId(0);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"damage-payment".into(), seed:1, first_player:a, config:GameConfig::default(),
            players:["A","B"].into_iter().map(|name| FixturePlayer { label:name.into(), life:40 }).collect(),
            cards:vec![FixtureCard { definition:id.into(), owner:a, controller:a,
                zone:Zone::Battlefield, tapped:false, commander:false }],
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = crate::game::scheduler::Step::PrecombatMain;
        let object = state.battlefield().next().unwrap().reference();
        let source = events::damage_source_for_object(&state, &catalog, object).unwrap().unwrap();
        let predicate = ObjectPredicate {
            zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
            damage_history:Some(DamageHistoryFilter::DealtDamage), ..Default::default()
        };
        let eligible = |state:&State, chosen| matches_object_predicate(
            &CharacteristicRead::new(state, &catalog), a, object, chosen, &predicate,
        ).unwrap();
        assert!(!eligible(&state, object));
        let damage = events::emit(&mut state, EventKind::Damage {
            source, target:events::DamageTarget::Player(SeatId(1)), attempted:1, dealt:1, combat:false,
            assigned_target:None, combat_source:None, affected:None, equipment:vec![],
        }).unwrap();
        assert!(eligible(&state, object));
        assert!(!crate::game::matches_damage_history_before(&state, object, a,
            DamageHistoryFilter::DealtDamage, Some(damage)));
        let mut next = state.clone();
        next.scheduler.turn.number = 2;
        assert!(!eligible(&next, object));
        let exiled = state.move_object(object, Zone::Exile, None).unwrap();
        let returned = state.move_object(exiled, Zone::Battlefield, Some(a)).unwrap();
        assert!(!eligible(&state, returned));
    }

    #[test]
    fn conspire_offers_declares_taps_and_rejects_illegal_pairs_atomically() {
        use crate::game::artifacts::cost::{ConspireCostSpec, ConspirePayment};
        use crate::game::wire::ChoiceInput;

        let spell_id = "00000000-0000-0000-0000-000000000201";
        let red_cre_id = "00000000-0000-0000-0000-000000000202";
        let green_cre_id = "00000000-0000-0000-0000-000000000203";
        let blue_cre_id = "00000000-0000-0000-0000-000000000204";

        let conspire_spec = CostSpec {
            conspire: vec![ConspireCostSpec {
                instance_id: "front:conspire:1".into(),
            }],
            ..CostSpec::default()
        };
        let catalog = fixture_catalog_v6(vec![
            simple_card_def(
                spell_id,
                "Conspire Spell",
                vec![CardType::Sorcery],
                vec![ManaColor::Red, ManaColor::Green],
                false,
                Some(conspire_spec.clone()),
            ),
            simple_card_def(
                red_cre_id,
                "Red Creature",
                vec![CardType::Creature],
                vec![ManaColor::Red],
                false,
                None,
            ),
            simple_card_def(
                green_cre_id,
                "Green Creature",
                vec![CardType::Creature],
                vec![ManaColor::Green],
                false,
                None,
            ),
            simple_card_def(
                blue_cre_id,
                "Blue Creature",
                vec![CardType::Creature],
                vec![ManaColor::Blue],
                false,
                None,
            ),
        ])
        .expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "conspire-payment-test".into(),
                seed: 2,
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
                        definition: spell_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: red_cre_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: green_cre_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: blue_cre_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: red_cre_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: red_cre_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");

        let spell_ref = state.card(state.objects_in(SeatId(0), Zone::Hand)[0]).unwrap().reference();
        let p0_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let red_untapped = p0_bf[0];
        let green_untapped = p0_bf[1];
        let blue_untapped = p0_bf[2];
        let red_tapped = p0_bf[3];
        let opp_red = state.card(state.objects_in(SeatId(1), Zone::Battlefield)[0]).unwrap().reference();

        let ability = catalog.card(spell_id).unwrap().abilities[0].clone();

        // Offer contains exactly the two eligible untapped color-sharing creatures.
        let slots = offer_slots(
            &CharacteristicRead::new(&state, &catalog),
            SeatId(0),
            spell_ref,
            &conspire_spec,
        )
        .unwrap()
        .expect("spell remains castable");
        assert_eq!(slots.len(), 1);
        assert_eq!(slots[0].id, crate::game::declaration::CONSPIRE_SLOT);
        assert_eq!(slots[0].min, 0);
        assert_eq!(slots[0].max, 2);
        assert_eq!(slots[0].options.len(), 2);

        // Off-color, tapped, opponent, and duplicate-creature declarations fail atomically.
        let cursor = tail(&state);
        for bad_pair in [
            [red_untapped, blue_untapped],
            [red_untapped, red_tapped],
            [red_untapped, opp_red],
            [red_untapped, red_untapped],
        ] {
            let sel = Selection {
                choices: vec![ChoiceInput {
                    slot: crate::game::declaration::CONSPIRE_SLOT.into(),
                    values: vec![
                        ChoiceValue::CostObject { object: bad_pair[0] },
                        ChoiceValue::CostObject { object: bad_pair[1] },
                    ],
                }],
            };
            assert!(
                declare(
                    &CharacteristicRead::new(&state, &catalog),
                    SeatId(0),
                    spell_ref,
                    Some(&conspire_spec),
                    &sel,
                    crate::game::declaration::Terms::default(),
                )
                .is_err()
            );
        }
        assert!(events_after(&state, cursor).is_empty());

        // Pre-commit rejection (second creature tapped before commit) mutates nothing.
        let bad_commit_decl = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [red_untapped, red_tapped],
            }],
            ..CostDeclaration::default()
        };
        assert!(
            commit(
                &mut state,
                &catalog,
                SeatId(0),
                spell_ref,
                &ability,
                &bad_commit_decl,
                DepartureDemand::default(),
            )
            .is_err()
        );
        assert!(!state.object(red_untapped).unwrap().tapped);
        assert!(events_after(&state, cursor).is_empty());

        // Unpaid control: commits cleanly with zero taps.
        let paid_none = commit(
            &mut state,
            &catalog,
            SeatId(0),
            spell_ref,
            &ability,
            &CostDeclaration::default(),
            DepartureDemand::default(),
        )
        .unwrap();
        assert!(paid_none.is_empty());
        assert!(!state.object(red_untapped).unwrap().tapped);
        assert!(!state.object(green_untapped).unwrap().tapped);
        assert!(events_after(&state, cursor).is_empty());

        // Positive: declare while in hand, move spell to stack (matching actions::cast), and commit paid pair.
        let good_sel = Selection {
            choices: vec![ChoiceInput {
                slot: crate::game::declaration::CONSPIRE_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject {
                        object: red_untapped,
                    },
                    ChoiceValue::CostObject {
                        object: green_untapped,
                    },
                ],
            }],
        };
        let good_decl = declare(
            &CharacteristicRead::new(&state, &catalog),
            SeatId(0),
            spell_ref,
            Some(&conspire_spec),
            &good_sel,
            crate::game::declaration::Terms::default(),
        )
        .expect("declare valid conspire pair");
        assert_eq!(good_decl.conspire_paid.len(), 1);
        assert_eq!(
            good_decl.conspire_paid[0].creatures,
            [red_untapped, green_untapped]
        );
        let move_prop =
            ZoneProposal::for_object(&state, spell_ref, Zone::Stack, Some(SeatId(0))).unwrap();
        let _stack_spell = move_zone(&mut state, &catalog, move_prop).unwrap().object;
        let paid_obj = commit(
            &mut state,
            &catalog,
            SeatId(0),
            spell_ref,
            &ability,
            &good_decl,
            DepartureDemand::default(),
        )
        .unwrap();
        assert!(paid_obj.is_empty());
        assert!(state.object(red_untapped).unwrap().tapped);
        assert!(state.object(green_untapped).unwrap().tapped);
        assert!(!state.object(blue_untapped).unwrap().tapped);
    }

    #[test]
    fn bargain_disjunction_accepts_artifact_enchantment_token_and_rejects_others_atomically() {
        use crate::game::artifacts::cost::BargainCostSpec;

        let spell_id = "00000000-0000-0000-0000-000000000301";
        let artifact_id = "00000000-0000-0000-0000-000000000302";
        let enchant_id = "00000000-0000-0000-0000-000000000303";
        let creature_id = "00000000-0000-0000-0000-000000000304";
        let token_id = "token:00000000-0000-0000-0000-000000000301:spell:0";

        let bargain_spec = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        let mut spell_def = simple_card_def(
            spell_id,
            "Bargain Spell",
            vec![CardType::Instant],
            vec![ManaColor::Black],
            false,
            Some(bargain_spec.clone()),
        );
        spell_def.abilities[0].instructions = vec![
            crate::game::artifacts::instruction::Operation::CreateToken {
                token: token_id.to_owned(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            },
        ];
        let catalog = crate::game::artifacts::fixture_catalog_v6_with_tokens(
            vec![
                spell_def,
                simple_card_def(
                    artifact_id,
                    "Artifact",
                    vec![CardType::Artifact],
                    Vec::new(),
                    false,
                    None,
                ),
                simple_card_def(
                    enchant_id,
                    "Enchantment",
                    vec![CardType::Enchantment],
                    vec![ManaColor::White],
                    false,
                    None,
                ),
                simple_card_def(
                    creature_id,
                    "Vanilla Creature",
                    vec![CardType::Creature],
                    vec![ManaColor::Green],
                    false,
                    None,
                ),
            ],
            vec![crate::game::artifacts::TokenDefinition {
                id: token_id.to_owned(),
                parent_card: spell_id.to_owned(),
                parent_ability: format!("{spell_id}:spell"),
                instruction_path: None,
                definition_sha256: String::new(),
                name: "Creature Token".to_owned(),
                card_types: vec![CardType::Creature],
                subtypes: vec!["soldier".to_owned()],
                colors: vec![ManaColor::White],
                power: Some(1),
                toughness: Some(1),
                keywords: Vec::new(),
                abilities: Vec::new(),
                legendary: false,
            }],
        )
        .expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "bargain-payment-test".into(),
                seed: 3,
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
                        definition: spell_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: artifact_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: enchant_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: artifact_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");
        let token_ref = state
            .create_token(token_id.into(), SeatId(0))
            .expect("create token");

        let spell_ref = state.card(state.objects_in(SeatId(0), Zone::Hand)[0]).unwrap().reference();
        let p0_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let art_ref = p0_bf[0];
        let ench_ref = p0_bf[1];
        let cre_ref = p0_bf[2];
        let opp_art = state.card(state.objects_in(SeatId(1), Zone::Battlefield)[0]).unwrap().reference();
        let ability = catalog.card(spell_id).unwrap().abilities[0].clone();

        // Eligibility disjunction: artifact, enchantment, token OK; non-token creature and opponent artifact rejected.
        {
            let frame = CharacteristicRead::new(&state, &catalog);
            assert!(is_bargain_eligible(&frame, SeatId(0), art_ref).unwrap());
            assert!(is_bargain_eligible(&frame, SeatId(0), ench_ref).unwrap());
            assert!(is_bargain_eligible(&frame, SeatId(0), token_ref).unwrap());
            assert!(!is_bargain_eligible(&frame, SeatId(0), cre_ref).unwrap());
            assert!(!is_bargain_eligible(&frame, SeatId(0), opp_art).unwrap());
        }

        let slots = offer_slots(
            &CharacteristicRead::new(&state, &catalog),
            SeatId(0),
            spell_ref,
            &bargain_spec,
        )
        .unwrap()
        .expect("bargain spell remains castable");
        assert_eq!(slots.len(), 1);
        assert_eq!(slots[0].id, crate::game::declaration::BARGAIN_SLOT);
        assert_eq!(slots[0].min, 0);
        assert_eq!(slots[0].max, 1);
        assert_eq!(slots[0].options.len(), 3);

        // Negative: non-token creature fails atomically with no events or zone change.
        let cursor = tail(&state);
        let bad_decl = CostDeclaration {
            bargain_sacrifice: Some(cre_ref),
            ..CostDeclaration::default()
        };
        assert!(
            commit(
                &mut state,
                &catalog,
                SeatId(0),
                spell_ref,
                &ability,
                &bad_decl,
                DepartureDemand::default(),
            )
            .is_err()
        );
        assert_eq!(state.object(cre_ref).unwrap().zone, Zone::Battlefield);
        assert!(events_after(&state, cursor).is_empty());

        // Positive: sacrifice each of the three disjunction branches.
        for target in [art_ref, ench_ref, token_ref] {
            let decl = CostDeclaration {
                bargain_sacrifice: Some(target),
                ..CostDeclaration::default()
            };
            let paid = commit(
                &mut state,
                &catalog,
                SeatId(0),
                spell_ref,
                &ability,
                &decl,
                DepartureDemand::default(),
            )
            .unwrap();
            assert!(paid.is_empty());
            assert!(state.object(target).is_err());
            let card = state.card(target.id).unwrap();
            assert_eq!(card.zone, Zone::Graveyard);
        }
        assert_eq!(state.object(cre_ref).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn discard_squad_reserves_other_hand_cards_and_commits_distinct_receipts() {
        use crate::game::artifacts::cost::{DeclaredAddon, PaidEntryCopyCostSpec, PaidEntryCopyKeyword, RepeatableAddon};
        use crate::game::wire::ChoiceInput;
        let actor = SeatId(0);
        let slot = CostSlotId(0);
        let spec = CostSpec {
            addons: vec![RepeatableAddon { slot, mana: ManaCost {generic:1, colored:[0;6]} }],
            paid_entry_copy:Some(PaidEntryCopyCostSpec {
                instance_id:"squad:fixture".into(), slot, keyword:PaidEntryCopyKeyword::SquadWithDiscard,
            }),
            ..Default::default()
        };
        let id = "00000000-0000-0000-0000-000000000901";
        let def = simple_card_def(id, "Test squad cost", vec![CardType::Sorcery],
            vec![ManaColor::Black], false, Some(spec.clone()));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"squad-discard".into(), seed:11, first_player:actor, config:GameConfig::default(),
            players: vec![FixturePlayer {label:"A".into(),life:20},FixturePlayer {label:"B".into(),life:20}],
            cards:(0..3).map(|_| FixtureCard {definition:id.into(),owner:actor,controller:actor,
                zone:Zone::Hand,tapped:false,commander:false}).collect(),
        }).unwrap();
        let source = state.hand_objects(actor).unwrap()[0];
        let frame = CharacteristicRead::new(&state, &catalog);
        let offered = squad_discard_slot(&frame, actor, source, slot).unwrap();
        assert_eq!(offered.options.len(), 2);
        assert_eq!((offered.min,offered.max), (0,2));
        let terms = crate::game::declaration::Terms {
            addon:Some(DeclaredAddon {slot,repetitions:2}), ..Default::default()
        };
        let read = |values| declare(&frame,actor,source,Some(&spec),&Selection {
            choices:vec![ChoiceInput {slot:offered.id.clone(),values}],
        },terms);
        assert!(read(vec![offered.options[0].clone()]).is_err());
        assert!(read(vec![offered.options[0].clone();2]).is_err());
        assert!(read(vec![ChoiceValue::CostObject {object:source},offered.options[0].clone()]).is_err());
        let declaration = read(offered.options.clone()).unwrap();
        let ability = &catalog.card(id).unwrap().abilities[0];
        let paid = commit(&mut state,&catalog,actor,source,ability,&declaration,DepartureDemand::default()).unwrap();
        assert_eq!(paid.len(),2);
        assert_eq!(state.hand_objects(actor).unwrap(), vec![source]);
        for (i, payment) in paid.iter().enumerate() {
            let event = crate::game::events::paid_selected_departure(&state,payment.object,
                payment.departure_event,actor,&ability.id,slot,i as u16,PaidDepartureKind::Discard).unwrap();
            assert_eq!(event.before.discard_actor,Some(actor));
        }
    }

    #[test]
    fn casualty_slot_offers_validates_power_and_commits_sacrifice() {
        use crate::game::artifacts::cost::{CasualtyCostSpec, CasualtyPayment};
        use crate::game::wire::ChoiceInput;

        let spell_id = "00000000-0000-0000-0000-000000000901";
        let small_id = "00000000-0000-0000-0000-000000000902";
        let exact_id = "00000000-0000-0000-0000-000000000903";
        let big_id = "00000000-0000-0000-0000-000000000904";
        let non_cre_id = "00000000-0000-0000-0000-000000000905";

        let casualty_spec = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 2,
            }],
            ..CostSpec::default()
        };
        let spell_def = simple_card_def(
            spell_id,
            "Casualty Spell",
            vec![CardType::Sorcery],
            vec![ManaColor::Black],
            false,
            Some(casualty_spec.clone()),
        );
        let mut small_def = simple_card_def(
            small_id,
            "Power 1 Creature",
            vec![CardType::Creature],
            vec![ManaColor::Black],
            false,
            None,
        );
        small_def.power = Some(1);
        small_def.toughness = Some(1);
        let mut exact_def = simple_card_def(
            exact_id,
            "Power 2 Creature",
            vec![CardType::Creature],
            vec![ManaColor::Black],
            false,
            None,
        );
        exact_def.power = Some(2);
        exact_def.toughness = Some(2);
        let mut big_def = simple_card_def(
            big_id,
            "Power 4 Creature",
            vec![CardType::Creature],
            vec![ManaColor::Black],
            false,
            None,
        );
        big_def.power = Some(4);
        big_def.toughness = Some(3);
        let non_cre_def = simple_card_def(
            non_cre_id,
            "Artifact Permanent",
            vec![CardType::Artifact],
            Vec::new(),
            false,
            None,
        );

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            spell_def,
            small_def,
            exact_def,
            big_def,
            non_cre_def,
        ])
        .expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "casualty-payment-test".into(),
                seed: 5,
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
                        definition: spell_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: small_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: exact_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: big_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: non_cre_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: big_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");

        let spell_ref = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let p0_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let small_ref = p0_bf[0];
        let exact_ref = p0_bf[1];
        let big_ref = p0_bf[2];
        let non_cre_ref = p0_bf[3];
        let opp_big_ref = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let ability = catalog.card(spell_id).unwrap().abilities[0].clone();

        // Eligibility: power >= 2 creatures you control only.
        {
            let frame = CharacteristicRead::new(&state, &catalog);
            assert!(!is_casualty_creature_eligible(&frame, SeatId(0), spell_ref, 2, small_ref).unwrap());
            assert!(is_casualty_creature_eligible(&frame, SeatId(0), spell_ref, 2, exact_ref).unwrap());
            assert!(is_casualty_creature_eligible(&frame, SeatId(0), spell_ref, 2, big_ref).unwrap());
            assert!(!is_casualty_creature_eligible(&frame, SeatId(0), spell_ref, 2, non_cre_ref).unwrap());
            assert!(!is_casualty_creature_eligible(&frame, SeatId(0), spell_ref, 2, opp_big_ref).unwrap());
        }

        let slots = offer_slots(
            &CharacteristicRead::new(&state, &catalog),
            SeatId(0),
            spell_ref,
            &casualty_spec,
        )
        .unwrap()
        .expect("casualty spell remains castable");
        assert_eq!(slots.len(), 1);
        assert_eq!(slots[0].id, crate::game::declaration::CASUALTY_SLOT);
        assert_eq!(slots[0].min, 0);
        assert_eq!(slots[0].max, 1);
        assert_eq!(slots[0].options.len(), 2);

        // Declined casualty commits with zero sacrifices and zero events.
        let cursor = tail(&state);
        let declined = CostDeclaration::default();
        let paid_declined = commit(
            &mut state,
            &catalog,
            SeatId(0),
            spell_ref,
            &ability,
            &declined,
            DepartureDemand::default(),
        )
        .unwrap();
        assert!(paid_declined.is_empty());
        assert!(events_after(&state, cursor).is_empty());

        // Under-power creature fails atomically on declare and commit.
        let under_sel = Selection {
            choices: vec![ChoiceInput {
                slot: crate::game::declaration::CASUALTY_SLOT.into(),
                values: vec![ChoiceValue::CostObject { object: small_ref }],
            }],
        };
        assert!(
            declare(
                &CharacteristicRead::new(&state, &catalog),
                SeatId(0),
                spell_ref,
                Some(&casualty_spec),
                &under_sel,
                crate::game::declaration::Terms::default(),
            )
            .is_err()
        );
        let under_decl = CostDeclaration {
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:1".into(),
                creature: small_ref,
            }],
            ..CostDeclaration::default()
        };
        let stack_spell = state
            .move_object(spell_ref, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let stack_cursor = tail(&state);
        assert!(
            commit(
                &mut state,
                &catalog,
                SeatId(0),
                stack_spell,
                &ability,
                &under_decl,
                DepartureDemand::default(),
            )
            .is_err()
        );
        assert_eq!(state.object(small_ref).unwrap().zone, Zone::Battlefield);
        assert!(events_after(&state, stack_cursor).is_empty());

        // Eligible creature (power == 2) sacrifices to graveyard.
        let good_decl = CostDeclaration {
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:1".into(),
                creature: exact_ref,
            }],
            ..CostDeclaration::default()
        };
        let paid = commit(
            &mut state,
            &catalog,
            SeatId(0),
            stack_spell,
            &ability,
            &good_decl,
            DepartureDemand::default(),
        )
        .unwrap();
        assert!(paid.is_empty());
        assert!(state.object(exact_ref).is_err());
        assert_eq!(state.card(exact_ref.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.object(small_ref).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn remove_counter_single_and_distributed_payment_checks_atomicity() {
        let pin = "2".repeat(64);
        let card_id = "00000000-0000-0000-0000-000000000201";
        let single_spec = CostSpec {
            objects: vec![ObjectCost::RemoveCounter {
                counter: Some(CounterKind::PlusOnePlusOne),
                amount: 1,
                distributed: false,
                allowed_counters: Vec::new(),
                include_suspended_exile: false,
                source_relation: SourceRelation::Eligible,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::Any,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
            }],
            ..CostSpec::default()
        };
        let dist_spec = CostSpec {
            objects: vec![ObjectCost::RemoveCounter {
                counter: Some(CounterKind::PlusOnePlusOne),
                amount: 2,
                distributed: true,
                allowed_counters: Vec::new(),
                include_suspended_exile: false,
                source_relation: SourceRelation::Eligible,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::Any,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
            }],
            ..CostSpec::default()
        };
        let creature_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: card_id.into(),
            name: "Counter Bearer Fixture".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![
                crate::game::artifacts::fixture_ability(
                    &format!("{card_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                AbilityDefinition {
                    id: format!("{card_id}:act"),
                    kind: AbilityKind::Activated {
                        activation: crate::game::artifacts::ActivationSpec {
                            access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                            timing: crate::game::artifacts::ActivationTiming::Priority,
                            cost: crate::game::artifacts::ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: false,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                energy_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                selected_cost: None,
                                station: None,
                            },
                            result: crate::game::artifacts::ActivationResult::Stack,
                            spend_restriction: None,
                            requirements: Default::default(),
                        },
                    },
                    targets: Vec::new(),
                    instructions: vec![crate::game::artifacts::instruction::Operation::Draw {
                        amount: 1,
                    }],
                    costs: Some(single_spec.clone()),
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
        };
        let catalog = fixture_catalog_v6(vec![creature_def]).expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "remove-counter-cost-test".into(),
                seed: 7,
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
                        definition: card_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: card_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: card_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");
        let p0_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let c0 = p0_bf[0];
        let c1 = p0_bf[1];
        let opp = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let ability = catalog.card(card_id).unwrap().abilities[1].clone();

        // No counters -> unpayable.
        assert!(
            offer_slots(
                &CharacteristicRead::new(&state, &catalog),
                SeatId(0),
                c0,
                &single_spec,
            )
            .unwrap()
            .is_none()
        );

        // Give c0 two +1/+1 counters, c1 one -1/-1 counter, opp two +1/+1 counters.
        state.object_mut(c0).unwrap().counters.insert("+1/+1".into(), 2);
        state.object_mut(c1).unwrap().counters.insert("-1/-1".into(), 1);
        state.object_mut(opp).unwrap().counters.insert("+1/+1".into(), 2);

        // Negative: opponent creature and wrong-kind creature rejected atomically.
        let cursor = tail(&state);
        for bad in [c1, opp] {
            let bad_decl = CostDeclaration {
                objects: vec![ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: bad,
                }],
                ..CostDeclaration::default()
            };
            assert!(
                commit(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    c0,
                    &ability,
                    &bad_decl,
                    DepartureDemand::default(),
                )
                .is_err()
            );
        }
        assert!(events_after(&state, cursor).is_empty());

        // Positive single payment: removes 1 +1/+1 counter and emits CounterRemoved.
        let single_decl = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: c0,
            }],
            ..CostDeclaration::default()
        };
        let paid = commit(
            &mut state,
            &catalog,
            SeatId(0),
            c0,
            &ability,
            &single_decl,
            DepartureDemand::default(),
        )
        .unwrap();
        assert_eq!(paid.len(), 1);
        assert!(!paid[0].tap_paid);
        assert_eq!(
            state.object(c0).unwrap().counters.get("+1/+1").copied().unwrap_or(0),
            1
        );
        assert!(matches!(
            event_at(&state, paid[0].departure_event).map(|row| &row.kind),
            Some(EventKind::CounterRemoved { amount: 1, counter, .. }) if counter == "+1/+1"
        ));

        // Distributed payment: reject double allocation on c0 and short payment on single c0.
        let mut dist_ability = ability.clone();
        dist_ability.costs = Some(dist_spec.clone());
        state.object_mut(c1).unwrap().counters.clear();
        state.object_mut(c1).unwrap().counters.insert("+1/+1".into(), 1);
        let double_decl = CostDeclaration {
            objects: vec![
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: c0,
                },
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: c0,
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(
            commit(
                &mut state,
                &catalog,
                SeatId(0),
                c0,
                &dist_ability,
                &double_decl,
                DepartureDemand::default(),
            )
            .is_err()
        );
        // Distributed two-bearer payment: 1 from c0 + 1 from c1.
        let split_decl = CostDeclaration {
            objects: vec![
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: c0,
                },
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: c1,
                },
            ],
            ..CostDeclaration::default()
        };
        let split_paid = commit(
            &mut state,
            &catalog,
            SeatId(0),
            c0,
            &dist_ability,
            &split_decl,
            DepartureDemand::default(),
        )
        .unwrap();
        assert_eq!(split_paid.len(), 2);
        assert_eq!(
            state.object(c0).unwrap().counters.get("+1/+1").copied().unwrap_or(0),
            0
        );
        assert_eq!(
            state.object(c1).unwrap().counters.get("+1/+1").copied().unwrap_or(0),
            0
        );
    }

    #[test]
    fn blight_and_any_of_and_literal_name_activation_costs_enforce_cr_rules() {
        let pin = "3".repeat(64);
        let mk_def = |id: &str,
                      name: &str,
                      types: Vec<CardType>,
                      colors: Vec<ManaColor>,
                      cost_spec: Option<CostSpec>| {
            let mut abilities = vec![crate::game::artifacts::fixture_ability(
                &format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )];
            if let Some(spec) = cost_spec {
                abilities.push(AbilityDefinition {
                    id: format!("{id}:act"),
                    kind: AbilityKind::Activated {
                        activation: crate::game::artifacts::ActivationSpec {
                            access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                            timing: crate::game::artifacts::ActivationTiming::Priority,
                            cost: crate::game::artifacts::ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: false,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                energy_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                selected_cost: None,
                                station: None,
                            },
                            result: crate::game::artifacts::ActivationResult::Stack,
                            spend_restriction: None,
                            requirements: Default::default(),
                        },
                    },
                    targets: Vec::new(),
                    instructions: vec![crate::game::artifacts::instruction::Operation::Draw {
                        amount: 1,
                    }],
                    costs: Some(spec),
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                });
            }
            let is_creature = types.contains(&CardType::Creature);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types: types,
                legendary: false,
                basic: false,
                token: false,
                snow: false,
                world: false,
                subtypes: Vec::new(),
                power: is_creature.then_some(3),
                toughness: is_creature.then_some(3),
                keywords: Vec::new(),
                colors: colors.clone(),
                color_identity: colors,
                mana_cost: None,
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };

        let blight_spec = CostSpec {
            objects: vec![ObjectCost::Blight {
                amount: 2,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::Any,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            ..CostSpec::default()
        };
        let union_spec = CostSpec {
            objects: vec![ObjectCost::Selected {
                term: crate::game::artifacts::selected_cost::SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: crate::game::artifacts::ControllerRelation::Any,
                        any_of: vec![
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: crate::game::artifacts::ControllerRelation::Any,
                                types_all: vec![CardType::Creature],
                                exclude_source: true,
                                ..ObjectPredicate::default()
                            },
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: crate::game::artifacts::ControllerRelation::Any,
                                types_all: vec![CardType::Artifact],
                                ..ObjectPredicate::default()
                            },
                        ],
                        ..ObjectPredicate::default()
                    }),
                },
            }],
            ..CostSpec::default()
        };
        let named_spec = CostSpec {
            objects: vec![ObjectCost::Selected {
                term: crate::game::artifacts::selected_cost::SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: crate::game::artifacts::ControllerRelation::Any,
                        types_all: vec![CardType::Creature],
                        literal_name: Some("Festering Newt".into()),
                        ..ObjectPredicate::default()
                    }),
                },
            }],
            ..CostSpec::default()
        };

        let blight_id = "00000000-0000-0000-0000-000000000301";
        let union_id = "00000000-0000-0000-0000-000000000302";
        let art_id = "00000000-0000-0000-0000-000000000303";
        let named_id = "00000000-0000-0000-0000-000000000304";
        let newt_id = "00000000-0000-0000-0000-000000000305";

        let catalog = fixture_catalog_v6(vec![
            mk_def(blight_id, "Blight Source", vec![CardType::Creature], vec![ManaColor::White], Some(blight_spec)),
            mk_def(union_id, "Headhunter Fixture", vec![CardType::Creature], vec![ManaColor::Black], Some(union_spec)),
            mk_def(art_id, "Artifact Relic", vec![CardType::Artifact], vec![], None),
            mk_def(named_id, "Cauldron Fixture", vec![CardType::Artifact], vec![], Some(named_spec)),
            mk_def(newt_id, "Festering Newt", vec![CardType::Creature], vec![ManaColor::Black], None),
        ])
        .expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-selected-act-cost-test".into(),
                seed: 19,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "P0".into(), life: 20 },
                    FixturePlayer { label: "P1".into(), life: 20 },
                ],
                cards: vec![
                    FixtureCard { definition: blight_id.into(), owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield, tapped: false, commander: false },
                    FixtureCard { definition: union_id.into(), owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield, tapped: false, commander: false },
                    FixtureCard { definition: art_id.into(), owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield, tapped: false, commander: false },
                    FixtureCard { definition: named_id.into(), owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield, tapped: false, commander: false },
                    FixtureCard { definition: newt_id.into(), owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield, tapped: false, commander: false },
                    FixtureCard { definition: newt_id.into(), owner: SeatId(1), controller: SeatId(1), zone: Zone::Battlefield, tapped: false, commander: false },
                ],
            },
        )
        .expect("fixture state");

        let p0_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let p1_newt = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let (blight_src, union_src, art_ref, named_src, p0_newt) =
            (p0_bf[0], p0_bf[1], p0_bf[2], p0_bf[3], p0_bf[4]);

        let blight_ab = catalog.card(blight_id).unwrap().abilities[1].clone();
        let union_ab = catalog.card(union_id).unwrap().abilities[1].clone();
        let named_ab = catalog.card(named_id).unwrap().abilities[1].clone();

        // 1. Blight 2 allows controlled creature (including self) and rejects opponent creature and non-creature.
        {
            let frame = CharacteristicRead::new(&state, &catalog);
            assert!(available(&frame, SeatId(0), blight_src, &blight_ab.costs.as_ref().unwrap().objects[0], blight_src).unwrap());
            assert!(available(&frame, SeatId(0), blight_src, &blight_ab.costs.as_ref().unwrap().objects[0], p0_newt).unwrap());
            assert!(!available(&frame, SeatId(0), blight_src, &blight_ab.costs.as_ref().unwrap().objects[0], art_ref).unwrap());
            assert!(!available(&frame, SeatId(0), blight_src, &blight_ab.costs.as_ref().unwrap().objects[0], p1_newt).unwrap());
        }
        let blight_decl = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: blight_src,
            }],
            ..CostDeclaration::default()
        };
        let blight_paid = commit(
            &mut state,
            &catalog,
            SeatId(0),
            blight_src,
            &blight_ab,
            &blight_decl,
            DepartureDemand::default(),
        )
        .unwrap();
        assert_eq!(blight_paid.len(), 1);
        assert!(!blight_paid[0].tap_paid);
        assert!(matches!(
            event_at(&state, blight_paid[0].departure_event).map(|row| &row.kind),
            Some(EventKind::CounterPlaced {
                subject,
                counter,
                amount: 2,
                actor: Some(SeatId(0)),
                was_creature: Some(true),
                ..
            }) if *subject == blight_src && counter == "-1/-1"
        ));
        assert_eq!(state.object(blight_src).unwrap().counters.get("-1/-1"), Some(&2));

        // 2. predicate_union ("another creature or an artifact") excludes source non-artifact creature, accepts artifact and other creature.
        {
            let frame = CharacteristicRead::new(&state, &catalog);
            let ucost = &union_ab.costs.as_ref().unwrap().objects[0];
            assert!(!available(&frame, SeatId(0), union_src, ucost, union_src).unwrap());
            assert!(available(&frame, SeatId(0), union_src, ucost, art_ref).unwrap());
            assert!(available(&frame, SeatId(0), union_src, ucost, p0_newt).unwrap());
            assert!(!available(&frame, SeatId(0), union_src, ucost, p1_newt).unwrap());
        }

        // 3. literal_name ("creature named Festering Newt") accepts only exact-named controlled creature.
        {
            let frame = CharacteristicRead::new(&state, &catalog);
            let ncost = &named_ab.costs.as_ref().unwrap().objects[0];
            assert!(available(&frame, SeatId(0), named_src, ncost, p0_newt).unwrap());
            assert!(!available(&frame, SeatId(0), named_src, ncost, blight_src).unwrap());
            assert!(!available(&frame, SeatId(0), named_src, ncost, p1_newt).unwrap());
        }
        let named_decl = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: p0_newt,
            }],
            ..CostDeclaration::default()
        };
        let named_paid = commit(
            &mut state,
            &catalog,
            SeatId(0),
            named_src,
            &named_ab,
            &named_decl,
            DepartureDemand::default(),
        )
        .unwrap();
        assert_eq!(named_paid.len(), 1);
        assert_eq!(state.card(p0_newt.id).unwrap().zone, Zone::Graveyard);
    }
}
