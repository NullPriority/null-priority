//! Battlefield activation submodule: `limits_and_costs`.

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

pub fn is_crew_slot(slot_id: &str) -> bool {
    slot_id == CREW_SLOT
}

pub fn is_saddle_slot(slot_id: &str) -> bool {
    slot_id == SADDLE_SLOT
}

/// Closed activation-limit policy helper aligned with `ActivationUseLimit`
/// and extensible for twice-per-turn, your-turn, sorcery, combat, pre-attackers,
/// upkeep, and exhaust limits.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationLimitWindow {
    OncePerTurn,
    TwicePerTurn,
    YourTurnOnly,
    SorceryOnly,
    CombatOnly,
    YourTurnBeforeAttackers,
    YourUpkeepOnly,
    ExhaustOnce,
}

impl From<ActivationUseLimit> for ActivationLimitWindow {
    fn from(limit: ActivationUseLimit) -> Self {
        match limit {
            ActivationUseLimit::OncePerTurn => Self::OncePerTurn,
            ActivationUseLimit::TwicePerTurn => Self::TwicePerTurn,
            ActivationUseLimit::YourTurnOnly => Self::YourTurnOnly,
            ActivationUseLimit::CombatOnly => Self::CombatOnly,
            ActivationUseLimit::SorceryTiming => Self::SorceryOnly,
            ActivationUseLimit::YourTurnBeforeAttackers => Self::YourTurnBeforeAttackers,
            ActivationUseLimit::YourUpkeepOnly => Self::YourUpkeepOnly,
            ActivationUseLimit::ExhaustOnce
            | ActivationUseLimit::OncePerObject
            | ActivationUseLimit::PowerUpOnce => Self::ExhaustOnce,
        }
    }
}

/// Note: for `ActivationLimitWindow::ExhaustOnce`, `uses_this_turn` alone does
/// not reflect `Card::PACKED_EXHAUST_USED` (per-object exhaust persists across
/// turns). Callers must also gate via `exhaust_activation_permitted` /
/// `state.activation_exhausted`.
pub fn activation_limit_permits(
    window: ActivationLimitWindow,
    uses_this_turn: u32,
    context: Option<PriorityContext>,
    in_combat_phase: bool,
) -> bool {
    match window {
        ActivationLimitWindow::OncePerTurn | ActivationLimitWindow::ExhaustOnce => {
            uses_this_turn == 0
        }
        ActivationLimitWindow::TwicePerTurn => uses_this_turn < 2,
        ActivationLimitWindow::YourTurnOnly => context.is_some_and(|ctx| ctx.is_active_player),
        ActivationLimitWindow::SorceryOnly => context.is_some_and(PriorityContext::sorcery_timing),
        ActivationLimitWindow::CombatOnly => in_combat_phase,
        ActivationLimitWindow::YourTurnBeforeAttackers => {
            context.is_some_and(|ctx| ctx.is_active_player) && !in_combat_phase
        }
        ActivationLimitWindow::YourUpkeepOnly => {
            context.is_some_and(|ctx| ctx.is_active_player && !ctx.sorcery_timing())
                && !in_combat_phase
        }
    }
}

pub(crate) fn has_exhaust_once_limit(spec: &ActivationSpec) -> bool {
    spec.requirements
        .all_limits()
        .any(|limit| {
            matches!(
                limit,
                ActivationUseLimit::ExhaustOnce
                | ActivationUseLimit::OncePerObject
                | ActivationUseLimit::PowerUpOnce
            )
        })
}

pub(crate) fn exhaust_activation_permitted(
    state: &State,
    schema_version: u16,
    source: ObjectRef,
    ability: &crate::game::artifacts::AbilityId,
    spec: &ActivationSpec,
) -> bool {
    !has_exhaust_once_limit(spec)
        || (schema_version >= 6 && !state.activation_exhausted(source, ability))
}

pub(crate) fn record_activation_usage(host: &dyn ActionsCastingHost,
    state: &mut State,
    schema_version: u16,
    source: ObjectRef,
    ability: &crate::game::artifacts::AbilityId,
    spec: &ActivationSpec,
    is_battlefield_loyalty: bool,
) -> Result<(), Error> {
    record_activation_usage_with_caps(host,
        state,
        schema_version,
        source,
        ability,
        spec,
        is_battlefield_loyalty,
        1,
        false,
    )
}

pub(crate) fn record_activation_usage_with_caps(host: &dyn ActionsCastingHost,
    state: &mut State,
    schema_version: u16,
    source: ObjectRef,
    ability: &crate::game::artifacts::AbilityId,
    spec: &ActivationSpec,
    is_battlefield_loyalty: bool,
    loyalty_cap: u32,
    extra_boast: bool,
) -> Result<(), Error> {
    if has_exhaust_once_limit(spec) {
        if schema_version < 6 {
            return Err(reject(
                "Exhaust activation limit requires schema version 6",
            ));
        }
        if state.activation_exhausted(source, ability) {
            return Err(reject(
                "Exhaust activation limit already used for this permanent",
            ));
        }
        host.record_exhaust_activation(state, source, ability)?;
        return Ok(());
    }
    let usage_cap = spec.requirements.usage_cap();
    if let Some(cap) = match (is_battlefield_loyalty, usage_cap) {
        (true, Some(cap)) => Some(cap.min(loyalty_cap)),
        (true, None) => Some(loyalty_cap),
        (false, Some(1)) if spec.requirements.boast && extra_boast => Some(2),
        (false, cap) => cap,
    } {
        if cap == 2
            && !activation_limit_permits(
                ActivationLimitWindow::TwicePerTurn,
                state.activation_uses_this_turn(source, ability),
                None,
                false,
            )
        {
            return Err(reject(
                "Twice-per-turn activation limit already reached this turn",
            ));
        }
        host.record_activation_use_with_limit(state, source, ability, cap)?;
    }
    Ok(())
}

/// Shared control-duration test for attack declarations and tap-symbol costs.
pub fn creature_can_attack_or_use_tap(
    state: &State,
    actor: SeatId,
    card: &Card,
    has_haste: bool,
) -> Result<bool, Error> {
    live_player(state, actor)?;
    Ok(card.controller == actor && (has_haste || state.controlled_since_own_turn_start(card)?))
}

pub(crate) fn other_zone_available(player: &Player, card: &Card, access: ActivationAccess) -> bool {
    let zone_ok = match access {
        ActivationAccess::CyclingHand | ActivationAccess::HandOwner => card.zone == Zone::Hand,
        ActivationAccess::HandOrCommandOwner => {
            matches!(card.zone, Zone::Hand | Zone::Command)
        }
        ActivationAccess::OwnGraveyard | ActivationAccess::GraveyardOwner => {
            card.zone == Zone::Graveyard
        }
        ActivationAccess::ExileOwner => card.zone == Zone::Exile,
        ActivationAccess::BattlefieldController | ActivationAccess::BattlefieldAnyPlayer => unreachable!(),
    };
    zone_ok
        && card.owner == player.id
        && card.physical.is_some()
        && card.known_to.contains(&player.id)
        && !card.face_down
}

pub(crate) fn is_loyalty_ability(spec: &ActivationSpec) -> bool {
    spec.cost.loyalty_delta.is_some()
        || spec
            .requirements
            .source_counter
            .is_some_and(|cost| cost.counter == CounterKind::Loyalty)
}

/// Exact loyalty counter removal amount for CR 606.4 negative loyalty costs.
/// Uses `unsigned_abs` so `i32::MIN` never overflows.
pub(crate) fn loyalty_removal_cost(spec: &ActivationSpec) -> u32 {
    match spec.cost.loyalty_delta {
        Some(delta) if delta < 0 => delta.unsigned_abs(),
        _ => 0,
    }
}

pub(crate) fn can_pay_energy(state: &State, actor: SeatId, amount: u32) -> Result<bool, Error> {
    if amount == 0 {
        return Ok(true);
    }
    Ok(state.player_energy(actor).map_err(Error::from)? >= amount)
}

pub(crate) fn pay_activation_energy(host: &dyn ActionsCastingHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    amount: u32,
) -> Result<(), Error> {
    if amount == 0 {
        return Ok(());
    }
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Energy payment requires schema version 6",
        ));
    }
    let available = state.player_energy(actor).map_err(Error::from)?;
    if available < amount {
        return Err(reject("Not enough energy counters to pay activation cost"));
    }
    let removed = host
        .remove_player_counters(state, actor, &PlayerCounterName::energy(), amount)
        .map_err(Error::from)?;
    if removed != amount {
        return Err(reject("Not enough energy counters to pay activation cost"));
    }
    Ok(())
}

pub(crate) fn crew_candidates(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
) -> Result<Vec<(ObjectRef, i64)>, Error> {
    let mut candidates = Vec::new();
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
        let reference = card.reference();
        let Some(facts) = frame.current(reference)? else {
            continue;
        };
        if !facts.has_type(CardType::Creature) {
            continue;
        }
        let contribution = host.crew_contribution(frame, reference, &facts)?;
        candidates.push((reference, contribution));
    }
    Ok(candidates)
}

pub fn can_crew(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    required_power: u32,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::with_host(state, catalog, host);
    let mut total_positive = 0i64;
    for (_, power) in crew_candidates(host, &frame, actor, source)? {
        if power > 0 {
            total_positive = total_positive.saturating_add(power);
            if total_positive >= i64::from(required_power) {
                return Ok(true);
            }
        }
    }
    Ok(total_positive >= i64::from(required_power))
}

pub const WATERBEND_SLOT: &str = "waterbend";

pub(crate) fn waterbend_candidates(
    frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, reserve_source: bool,
) -> Result<Vec<ObjectRef>, Error> {
    let mut candidates = Vec::new();
    for card in frame.state().battlefield() {
        let object = card.reference();
        // Eligibility uses the public battlefield characteristics of the
        // permanent, including a face-down creature's public form.
        if card.phased_out || card.tapped || (reserve_source && object == source)
            || (card.face_down && frame.state().face_down_form(object).is_none())
        {
            continue;
        }
        if let Some(facts) = frame.current(object)?
            && facts.controller == actor
            && (facts.has_type(CardType::Artifact) || facts.has_type(CardType::Creature))
        {
            candidates.push(object);
        }
    }
    Ok(candidates)
}

pub(crate) fn selected_waterbend(host: &dyn ActionsCastingHost,
    state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef,
    spec: &ActivationSpec, selection: &Selection,
) -> Result<Vec<ObjectRef>, Error> {
    let values = choice_values(selection, WATERBEND_SLOT);
    if values.is_empty() { return Ok(Vec::new()); }
    if values.len() > usize::from(spec.requirements.waterbend.unwrap_or(0)) {
        return Err(reject("Too many Waterbend payments"));
    }
    let eligible = waterbend_candidates(&CharacteristicRead::with_host(state, catalog, host), actor, source, spec.cost.tap_source)?;
    let mut result = Vec::new();
    for value in values {
        let ChoiceValue::CostObject { object } = value else {
            return Err(reject("Waterbend requires an exact permanent"));
        };
        if !eligible.contains(object) || result.contains(object) {
            return Err(reject("Waterbend requires distinct eligible untapped permanents"));
        }
        result.push(*object);
    }
    Ok(result)
}

/// A cheaper quote alone is insufficient if it consumes the same tap as
/// a mana source. Search only the candidates that can affect funding.
pub(crate) fn waterbend_minimum(
    payment: &PaymentWindow<'_>, candidates: &[ObjectRef], maximum: u16, funding: &[FundingGroup],
) -> Result<Option<u16>, Error> {
    fn possible(
        payment: &PaymentWindow<'_>, choices: &[(usize, ObjectRef)], needed: usize,
        chosen: &mut Vec<ObjectRef>, visits: &mut usize,
    ) -> Result<bool, Error> {
        *visits = visits.checked_sub(1).ok_or_else(|| Error::new(
            ErrorCode::UnsupportedCapability, "Waterbend exceeded the ordered funding search bound",
        ))?;
        if needed == 0 { return Ok(payment.clone().with_waterbend(chosen)?.payable()); }
        if needed > choices.len() { return Ok(false); }
        for i in 0..=choices.len() - needed {
            // Equal profiles differ only in which exact permanent is used.
            // Skip permutations for feasibility, never for the player's choices.
            if i > 0 && choices[i].0 == choices[i - 1].0 { continue; }
            chosen.push(choices[i].1);
            let found = possible(payment, &choices[i+1..], needed-1, chosen, visits)?;
            chosen.pop();
            if found { return Ok(true); }
        }
        Ok(false)
    }
    if payment.payable() { return Ok(Some(0)); }
    let mut profiles = std::collections::BTreeMap::new();
    let mut fuel = Vec::new();
    let mut other = Vec::new();
    for object in candidates {
        if let Some(group) = funding.iter().find(|group| group.source == *object) {
            let profile: Vec<_> = group.modes.iter()
                .map(|step| (step.input, step.output_lots().collect::<Vec<_>>()))
                .collect();
            let ordinal = profiles.len();
            let class = *profiles.entry(profile).or_insert(ordinal);
            fuel.push((class, *object));
        } else {
            other.push(*object);
        }
    }
    fuel.sort_unstable();
    let mut budget = crate::actions::funding::MAX_ORDERED_VISITS;
    for n in 1..=maximum {
        let mut chosen: Vec<_> = other.iter().copied().take(usize::from(n)).collect();
        if possible(payment, &fuel, usize::from(n) - chosen.len(), &mut chosen, &mut budget)? {
            return Ok(Some(n));
        }
    }
    Ok(None)
}

pub(crate) fn saddle_candidates(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
) -> Result<Vec<(ObjectRef, i64)>, Error> {
    let mut candidates = Vec::new();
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
        let reference = card.reference();
        let Some(facts) = frame.current(reference)? else {
            continue;
        };
        if !facts.has_type(CardType::Creature) {
            continue;
        }
        if let Some(power) = facts.power {
            let bonus = host.crew_power_bonus_for_object(frame, reference, true)?;
            let effective = i64::from(power).saturating_add(i64::from(bonus));
            candidates.push((reference, effective));
        }
    }
    Ok(candidates)
}

pub(crate) fn can_saddle(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    required_power: u32,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::with_host(state, catalog, host);
    let mut total_positive = 0i64;
    for (_, power) in saddle_candidates(host, &frame, actor, source)? {
        if power > 0 {
            total_positive = total_positive.saturating_add(power);
            if total_positive >= i64::from(required_power) {
                return Ok(true);
            }
        }
    }
    Ok(total_positive >= i64::from(required_power))
}

pub(crate) fn loyalty_uses_this_turn(
    state: &State,
    card: &Card,
    def: &crate::game::artifacts::CardDefinition,
) -> u32 {
    def.all_face_abilities()
        .filter(|other| {
            matches!(&other.kind, AbilityKind::Activated { activation } if is_loyalty_ability(activation))
        })
        .map(|other| state.activation_uses_this_turn(card.reference(), &other.id))
        .fold(0u32, u32::saturating_add)
}

