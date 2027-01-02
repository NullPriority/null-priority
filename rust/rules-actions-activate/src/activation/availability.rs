//! Battlefield activation submodule: `availability`.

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

fn collect_static_permissions(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<StaticPermissionSource>, Error> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let frame = CharacteristicRead::with_host(state, catalog, host);
    let mut sources = Vec::new();
    for card in state.battlefield() {
        if card.controller != actor || card.phased_out || card.face_down {
            continue;
        }
        let Some(active) = host.active_source_abilities(state, catalog, card.reference())? else {
            continue;
        };
        for program in active.programs {
            if !host.component_ability_active(
                state,
                catalog,
                card.reference(),
                &program.id,
            )? {
                continue;
            }
            if let AbilityKind::StaticActionPermission { permission } = program.kind {
                sources.push(StaticPermissionSource {
                    source: card.reference(),
                    controller: card.controller,
                    permission,
                });
            }
        }
    }
    Ok(sources)
}

fn equip_at_instant_permitted(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    spec: &ActivationSpec,
) -> Result<bool, Error> {
    if spec.requirements.attachment != Some(AttachmentActivation::Equip) {
        return Ok(false);
    }
    let static_permissions = collect_static_permissions(host, state, catalog, actor)?;
    host.can_activate_equip_at_instant(state, actor, &static_permissions)
}

pub(crate) fn multiply_tap_mana_bundle(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    bundle: ManaBundle,
) -> Result<ManaBundle, Error> {
    let static_permissions = collect_static_permissions(host, state, catalog, actor)?;
    if static_permissions.is_empty() {
        return Ok(bundle);
    }
    let is_basic_land = state
        .object(source)
        .ok()
        .and_then(|card| definition(catalog, card).ok())
        .is_some_and(|def| def.basic && def.has_type(CardType::Land));
    let factor = host.effective_tap_mana_multiplier(state, actor, is_basic_land, &static_permissions)?;
    if factor == 1 {
        return Ok(bundle);
    }
    let mut multiplied = [0u32; 6];
    for (slot, &amount) in multiplied.iter_mut().zip(bundle.iter()) {
        *slot = amount
            .checked_mul(factor)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Mana multiplier overflow"))?;
    }
    Ok(multiplied)
}

pub(crate) fn active_mana_spending_modes(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<StaticManaSpendingMode>, Error> {
    let static_permissions = collect_static_permissions(host, state, catalog, actor)?;
    host.static_mana_spending_modes(state, actor, &static_permissions)
}

pub(crate) fn resolve_static_mana_spend(
    pool: ManaBundle,
    requested: ManaBundle,
    modes: &[StaticManaSpendingMode],
    for_creature: bool,
) -> ManaBundle {
    if modes.is_empty() {
        return requested;
    }
    let has_any = modes.contains(&StaticManaSpendingMode::AnyColor)
        || (for_creature && modes.contains(&StaticManaSpendingMode::AnyTypeCreature));
    let has_white_as_red = modes.contains(&StaticManaSpendingMode::WhiteAsRed);
    if !has_any && !has_white_as_red {
        return requested;
    }
    let mut remaining = pool;
    let mut actual = [0u32; 6];
    let mut deficit = [0u32; 6];
    for color in 0..6 {
        let take = requested[color].min(remaining[color]);
        actual[color] += take;
        remaining[color] -= take;
        deficit[color] = requested[color] - take;
    }
    let red_idx = ManaColor::Red.index();
    let white_idx = ManaColor::White.index();
    if has_white_as_red && deficit[red_idx] > 0 && remaining[white_idx] > 0 {
        let take = deficit[red_idx].min(remaining[white_idx]);
        actual[white_idx] += take;
        remaining[white_idx] -= take;
        deficit[red_idx] -= take;
    }
    if has_any {
        for color in 0..6 {
            let mut need = deficit[color];
            if need == 0 {
                continue;
            }
            for donor in 0..6 {
                if need == 0 {
                    break;
                }
                let take = need.min(remaining[donor]);
                actual[donor] += take;
                remaining[donor] -= take;
                need -= take;
            }
            deficit[color] = need;
        }
    }
    if deficit.iter().any(|&d| d > 0) {
        return requested;
    }
    actual
}

fn timing_permits(
    host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player_id: SeatId,
    spec: &ActivationSpec,
    loyalty: bool,
    context: Option<PriorityContext>,
) -> Result<bool, Error> {
    if loyalty {
        return Ok(context.is_some_and(PriorityContext::sorcery_timing));
    }
    match spec.timing {
        ActivationTiming::Priority => Ok(true),
        ActivationTiming::Sorcery => Ok(context.is_some_and(PriorityContext::sorcery_timing)
            || equip_at_instant_permitted(host, state, catalog, player_id, spec)?),
        // CR 503: "Activate only during upkeep" (any player's upkeep step; stack may be non-empty).
        ActivationTiming::AnyUpkeep => Ok(context.is_some() && turn(state).step == Step::Upkeep),
        ActivationTiming::EndCombat => Ok(context.is_some() && turn(state).step == Step::EndCombat),
        // CR 504: "Activate only during your draw step" (activator is active player in Draw step).
        ActivationTiming::ActivatorsDrawStep => Ok(context.is_some_and(|ctx| ctx.is_active_player)
            && turn(state).active == player_id
            && turn(state).step == Step::Draw),
        // CR 307.5 variant: "Activate only during an opponent's turn, as a sorcery"
        // (opponent's main phase with an empty stack).
        ActivationTiming::OpponentsSorcery => Ok(context
            .is_some_and(|ctx| !ctx.is_active_player && ctx.in_main_phase && ctx.stack_is_empty)),
        ActivationTiming::SourceOpponentsSorcery => {
            Ok(context.is_some_and(PriorityContext::sorcery_timing))
        }
    }
}

fn battlefield_available(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    player: &Player,
    card: &Card,
    spec: &ActivationSpec,
    ability: &crate::game::artifacts::AbilityId,
    context: Option<PriorityContext>,
) -> Result<bool, Error> {
    let state = frame.state();
    let catalog = frame.catalog();
    let loyalty = is_loyalty_ability(spec);
    let temporary_grant = host.temporary_activation_def(catalog, ability).is_some();
    if card.zone != Zone::Battlefield
        || (card.controller != player.id && spec.access != ActivationAccess::BattlefieldAnyPlayer)
        || (spec.timing == ActivationTiming::SourceOpponentsSorcery && card.controller == player.id)
        || card.phased_out
        || (card.face_down && !temporary_grant)
        || (spec.cost.tap_source && card.tapped)
        || (spec.cost.untap_source && (!card.tapped
            || host.attached_untap_prohibited(state, catalog, card.reference())?))
    {
        return Ok(false);
    }
    if spec.requirements.source_payment == Some(
        crate::game::artifacts::activation_requirements::ActivationSourcePayment::PlaceMinusOneMinusOne,
    ) && card.counters.get("-1/-1") == Some(&u32::MAX) {
        return Ok(false);
    }
    if spec.requirements.pay_mana_of_source_chosen_color && state.chosen_color(card.reference()).is_none() {
        return Ok(false);
    }
    let self_loyalty_instant = loyalty
        && context.is_some()
        && host.source_has_self_loyalty_instant(state, catalog, card.reference())?;
    if !self_loyalty_instant
        && !timing_permits(host, state, catalog, player.id, spec, loyalty, context)?
    {
        return Ok(false);
    }
    if catalog.schema_version() >= 6
        && !frame.ability_available(card.reference(), ability)?
    {
        let synthesized = synthesized_intrinsic_mana_ability(host,
            frame,
            card,
            ability,
        )?
        .is_some();
        if !synthesized
            && (host.temporary_activation_def(catalog, ability).is_none()
                || !host.temporary_activation_active_frame(
                    frame, card.reference(),
                )?.iter().any(|candidate| candidate.id == *ability))
        {
            return Ok(false);
        }
    }
    if catalog.schema_version() >= 6
        && host.activation_rule_blocks(
            frame,
            player.id,
            card.reference(),
            matches!(spec.result, ActivationResult::Mana(_)),
            loyalty,
            spec.access == ActivationAccess::CyclingHand,
        )?
    {
        return Ok(false);
    }
    if !host.activation_limits_permit(
        state,
        card,
        ability,
        &spec.requirements,
        context,
    )? && !host.extra_boast_permitted(
        state, catalog, player.id, card, ability, &spec.requirements,
    )? {
        return Ok(false);
    }
    if let Some(expected) = spec.requirements.class_level_equals {
        if card.permanent_statuses().class_level.unwrap_or(1) != expected {
            return Ok(false);
        }
    }
    if !exhaust_activation_permitted(
        state,
        catalog.schema_version(),
        card.reference(),
        ability,
        spec,
    ) {
        return Ok(false);
    }
    if spec.requirements.mana_self_damage == Some(0) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Mana self-damage amount must be positive",
        ));
    }
    if spec.requirements.mana_self_damage.is_some()
        && (catalog.schema_version() < 6
            || spec.cost.sacrifice_source
            || spec.cost.exile_source
            || !matches!(spec.result, ActivationResult::Mana(_))
            || host.damage_source_for_object(state, catalog, card.reference())
                .map_err(Error::from)?
                .is_none())
    {
        return Ok(false);
    }
    if spec.requirements.skip_actor_untap
        && (catalog.schema_version() < 6
            || spec.cost.sacrifice_source
            || spec.cost.exile_source
            || !matches!(spec.result, ActivationResult::Mana(_)))
    {
        return Ok(false);
    }
    if !temporary_grant && state.synthetic_token_form(card.reference()).is_some() {
        return Ok(false);
    }
    let def = definition(catalog, card)?;
    if loyalty {
        let loyalty_cap = host.controlled_planeswalker_loyalty_cap(state, catalog, player.id)?;
        if loyalty_uses_this_turn(state, card, def) >= loyalty_cap {
            return Ok(false);
        }
        let needed = loyalty_removal_cost(spec);
        if needed > 0 {
            let current = card
                .counters
                .get(counter_name(CounterKind::Loyalty))
                .copied()
                .unwrap_or(0);
            if current < needed {
                return Ok(false);
            }
        }
    }
    use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
    match spec.requirements.source_payment {
        Some(ActivationSourcePayment::MillOne) if state.top_of_library(player.id).is_none() => return Ok(false),
        Some(ActivationSourcePayment::CommanderIdentityLife)
            if !host.can_pay_life_with_catalog(state, catalog, player.id,
                host.commander_identity_life_due(state, catalog, player.id)?)? => return Ok(false),
        Some(ActivationSourcePayment::HalfLifeUp) if !host.can_pay_life_with_catalog(
            state, catalog, player.id, ActivationSourcePayment::half_life_up(player.life),
        )? => return Ok(false),
        _ => {}
    }
    if spec.cost.life_payment > 0
        && (catalog.schema_version() < 6
            || !host.can_pay_life_with_catalog(state, catalog, player.id, spec.cost.life_payment).map_err(Error::from)?)
    {
        return Ok(false);
    }
    if spec.cost.energy_payment > 0
        && (catalog.schema_version() < 6
            || !can_pay_energy(state, player.id, spec.cost.energy_payment)?)
    {
        return Ok(false);
    }
    if let Some(required_power) = spec.cost.crew_power {
        if !can_crew(host, state, catalog, player.id, card.reference(), required_power)? {
            return Ok(false);
        }
    }
    if let Some(required_power) = spec.requirements.saddle_threshold {
        if !can_saddle(host, state, catalog, player.id, card.reference(), required_power)? {
            return Ok(false);
        }
    }
    if (spec.cost.tap_source || spec.cost.untap_source)
        && frame.target_facts(card.reference())?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
    {
        let creature = host.effective_creature(state, catalog, card.reference())?.ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Missing creature characteristics")
        })?;
        let has_haste = creature.has_keyword(Keyword::Haste)
            || host.can_activate_controlled_creature_as_haste(state, catalog, player.id)?;
        if !creature_can_attack_or_use_tap(
            state,
            player.id,
            card,
            has_haste,
        )? {
            return Ok(false);
        }
    }
    host.activation_requirements_hold(state, catalog, player.id, card, &spec.requirements)
}

pub fn available(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    card: &Card,
    spec: &ActivationSpec,
    ability: &crate::game::artifacts::AbilityId,
    context: Option<PriorityContext>,
) -> Result<bool, Error> {
    available_in(host, &CharacteristicRead::with_host(state, catalog, host), player, card, spec, ability, context)
}

/// Offer generation and funding may ask about the same source. The read
/// holds only immutable characteristics, never a permission or payment.
pub fn available_in(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    player: &Player,
    card: &Card,
    spec: &ActivationSpec,
    ability: &crate::game::artifacts::AbilityId,
    context: Option<PriorityContext>,
) -> Result<bool, Error> {
    let state = frame.state();
    let catalog = frame.catalog();
    if !matches!(spec.access, ActivationAccess::BattlefieldController | ActivationAccess::BattlefieldAnyPlayer) {
        if !timing_permits(host, state, catalog, player.id, spec, false, context)? {
            return Ok(false);
        }
        if !host.activation_limits_permit(
            state,
            card,
            ability,
            &spec.requirements,
            context,
        )? {
            return Ok(false);
        }
        // `state::objects::record_activation_use` and `record_exhaust_activation`
        // require a battlefield object; fail closed for off-battlefield usage caps
        // and exhaust limits until State tracks them.
        if spec.requirements.usage_cap().is_some() || has_exhaust_once_limit(spec) {
            return Ok(false);
        }
        if spec.requirements.mana_self_damage.is_some()
            || spec.requirements.skip_actor_untap
        {
            return Ok(false);
        }
        // Off-battlefield sources cannot be tapped, untapped, or sacrificed as activation costs.
        if spec.cost.tap_source || spec.cost.untap_source || spec.cost.sacrifice_source {
            return Ok(false);
        }
        // `exile_source` requires schema-v6, an owner zone that admits
        // `PaidDepartureKind::Exile` (`OwnGraveyard`, `GraveyardOwner`, `HandOwner`;
        // never `CyclingHand` discard or `ExileOwner`), and either a stack ability or
        // `HandOwner` fixed-bundle mana.
        let hand_exile_fixed_mana = spec.access == ActivationAccess::HandOwner
            && matches!(spec.result, ActivationResult::Mana(ManaOutput::FixedBundle(_)));
        if spec.cost.exile_source
            && (catalog.schema_version() < 6
                || (!matches!(spec.result, ActivationResult::Stack) && !hand_exile_fixed_mana)
                || !matches!(
                    spec.access,
                    ActivationAccess::OwnGraveyard
                        | ActivationAccess::GraveyardOwner
                        | ActivationAccess::HandOwner
                ))
        {
            return Ok(false);
        }
        // `discard_source` requires schema-v6, `ActivationAccess::HandOwner`
        // (never `CyclingHand`, which implies discard and emits `EventKind::Cycled`),
        // a stack ability, and no conflicting source cost.
        if spec.cost.discard_source
            && (catalog.schema_version() < 6
                || spec.access != ActivationAccess::HandOwner
                || !matches!(spec.result, ActivationResult::Stack)
                || spec.cost.exile_source)
        {
            return Ok(false);
        }
        // `events::pay_activation_life` admits schema-v6 owner-zone life payments
        // (`GraveyardOwner`, `ExileOwner`, `HandOwner`) and rejects other off-battlefield modes.
        if spec.cost.life_payment > 0
            && (catalog.schema_version() < 6
                || !matches!(
                    spec.access,
                    ActivationAccess::GraveyardOwner
                        | ActivationAccess::ExileOwner
                        | ActivationAccess::HandOwner
                        | ActivationAccess::CyclingHand
                )
                || !host.can_pay_life_with_catalog(state, catalog, player.id, spec.cost.life_payment).map_err(Error::from)?)
        {
            return Ok(false);
        }
        if spec.cost.energy_payment > 0
            && (catalog.schema_version() < 6
                || !matches!(
                    spec.access,
                    ActivationAccess::GraveyardOwner
                        | ActivationAccess::ExileOwner
                        | ActivationAccess::HandOwner
                )
                || !can_pay_energy(state, player.id, spec.cost.energy_payment)?)
        {
            return Ok(false);
        }
        if !host.activation_requirements_hold(
            state,
            catalog,
            player.id,
            card,
            &spec.requirements,
        )? {
            return Ok(false);
        }
        if np_card_program::vocabulary::ninjutsu::is_ninjutsu_activation(spec)
            && !host.ninjutsu_available(state, catalog, player.id, spec)?
        {
            return Ok(false);
        }
        return Ok(other_zone_available(player, card, spec.access));
    }
    battlefield_available(host, frame, player, card, spec, ability, context)
}
