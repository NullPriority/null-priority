//! Battlefield activations use one admission, payment and stack path.

use std::collections::BTreeSet;

use super::funding::{FundingGroup, FundingStep};
use super::modal_targets;
use super::payment::{PaymentPlan, PaymentWindow, Price};
use super::resources::SpendScope;
use super::{
    ActionOutcome, PaidCostReceipt, PriorityContext, TargetContext, choice_values, definition,
    live_player, reject,
};
use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
use crate::game::artifacts::activation_requirements::{
    ActivationPriceOption, ActivationRequirements, ActivationUseLimit, PaidActivationPrice,
};
use crate::game::artifacts::cost::{CostSlotId, PaidObjectCost};
use crate::game::artifacts::entry::BasicLandType;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationResult, ActivationTiming,
    CardType, Catalog, CounterKind, Keyword, ManaBundle, ManaColor, ManaCost, ManaOutput,
};
use crate::game::events::{
    CounterDirection, DepartureCause, DepartureDemand, EventKind, PaidCounterRemoval,
    PaidDepartureKind, ResolvedCounterLeg, ZoneProposal, can_pay_life, commit_counters,
    commit_mana_production_with_undo, counter_name, damage_source_for_object, mana_modes,
    move_zone, move_zone_for_cost, pay_activation_life, pay_selected_tap, prepare_counter_payment,
    prepare_mana_production, prepare_resolved_counters, publish_action_event,
};
use crate::game::layers::{CharacteristicRead, active_source_abilities, effective_creature};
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
pub(super) const CREW_SLOT: &str = "crew_tap";
const INTRINSIC_MANA_INFIX: &str = ":static:front:intrinsic-mana-";
pub(super) const CANONICAL_BASIC_LAND_TYPES: [BasicLandType; 5] = [
    BasicLandType::Plains,
    BasicLandType::Island,
    BasicLandType::Swamp,
    BasicLandType::Mountain,
    BasicLandType::Forest,
];

pub(super) fn basic_land_mana_color(basic: BasicLandType) -> ManaColor {
    match basic {
        BasicLandType::Plains => ManaColor::White,
        BasicLandType::Island => ManaColor::Blue,
        BasicLandType::Swamp => ManaColor::Black,
        BasicLandType::Mountain => ManaColor::Red,
        BasicLandType::Forest => ManaColor::Green,
    }
}

pub(super) fn basic_land_mana_bundle(basic: BasicLandType) -> ManaBundle {
    let mut bundle = [0u32; 6];
    bundle[basic_land_mana_color(basic).index()] = 1;
    bundle
}

pub(super) fn intrinsic_mana_ability_id(card_id: &str, basic: BasicLandType) -> String {
    format!("{card_id}{INTRINSIC_MANA_INFIX}{}", basic.as_str())
}

pub(super) fn parse_intrinsic_mana_ability_id(
    card_id: &str,
    ability_id: &str,
) -> Option<BasicLandType> {
    let rest = ability_id.strip_prefix(card_id)?;
    let subtype = rest.strip_prefix(INTRINSIC_MANA_INFIX)?;
    BasicLandType::parse(subtype)
}

pub(super) fn intrinsic_mana_spec(basic: BasicLandType) -> ActivationSpec {
    ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: true,
            sacrifice_source: false,
            exile_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        },
        result: ActivationResult::Mana(ManaOutput::FixedBundle(basic_land_mana_bundle(basic))),
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    }
}

fn matches_intrinsic_mana_ability(
    ability: &AbilityDefinition,
    card_id: &str,
    basic: BasicLandType,
) -> bool {
    if ability.id == intrinsic_mana_ability_id(card_id, basic) {
        return true;
    }
    let bundle = basic_land_mana_bundle(basic);
    ability.targets.is_empty()
        && ability.instructions.is_empty()
        && ability.costs.is_none()
        && ability.modes.is_empty()
        && ability.target_groups.is_empty()
        && matches!(
            &ability.kind,
            AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.timing == ActivationTiming::Priority
                    && activation.cost.tap_source
                    && !activation.cost.sacrifice_source
                    && !activation.cost.exile_source
                    && !activation.cost.costs_mana()
                    && !activation.cost.has_non_mana_payment()
                    && activation.requirements.is_empty()
                    && activation.spend_restriction.is_none()
                    && activation.result
                        == ActivationResult::Mana(ManaOutput::FixedBundle(bundle))
        )
}

/// CR 305.6: Synthesize `{T}: Add {C}` intrinsic mana abilities for a schema-v6
/// battlefield permanent that currently has the Land card type and one or more
/// basic land subtypes (including those gained via `AttachedFormChange::AddBasicLandTypes`
/// from *Stormtide Leviathan*, *Dryad of the Ilysian Grove*, *Prismatic Omen*,
/// *Nylea's Presence*, *Ashaya*, *Swampbenders*, *Khod*, etc.), omitting any
/// basic land type already covered by an active printed intrinsic mana ability
/// and failing closed when the permanent has lost all abilities (Layer 6).
#[allow(dead_code)]
pub(super) fn synthesized_intrinsic_mana_abilities(
    frame: &CharacteristicRead<'_>,
    card: &Card,
) -> Result<Vec<AbilityDefinition>, Error> {
    if frame.catalog().schema_version() < 6
        || card.zone != Zone::Battlefield
        || card.phased_out
        || card.face_down
        || frame.state().synthetic_token_form(card.reference()).is_some()
    {
        return Ok(Vec::new());
    }
    let Some(active) = active_source_abilities(frame, card.reference())? else {
        return Ok(Vec::new());
    };
    let Some(facts) = frame.current(card.reference())? else {
        return Ok(Vec::new());
    };
    if !facts.has_type(CardType::Land) {
        return Ok(Vec::new());
    }
    let mut present = [false; 5];
    for subtype in &facts.subtypes {
        if let Some(basic) = BasicLandType::parse(&subtype.to_ascii_lowercase()) {
            let slot = match basic {
                BasicLandType::Plains => 0,
                BasicLandType::Island => 1,
                BasicLandType::Swamp => 2,
                BasicLandType::Mountain => 3,
                BasicLandType::Forest => 4,
            };
            present[slot] = true;
        }
    }
    let card_id = active.registry_owner.id.as_str();
    let mut synthesized = Vec::new();
    for (slot, &basic) in CANONICAL_BASIC_LAND_TYPES.iter().enumerate() {
        if !present[slot] {
            continue;
        }
        if active
            .programs
            .iter()
            .any(|ability| matches_intrinsic_mana_ability(ability, card_id, basic))
        {
            continue;
        }
        synthesized.push(AbilityDefinition {
            id: intrinsic_mana_ability_id(card_id, basic),
            kind: AbilityKind::Activated {
                activation: intrinsic_mana_spec(basic),
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });
    }
    Ok(synthesized)
}

pub(crate) fn synthesized_intrinsic_mana_ability(
    frame: &CharacteristicRead<'_>,
    card: &Card,
    ability_id: &str,
) -> Result<Option<AbilityDefinition>, Error> {
    if parse_intrinsic_mana_ability_id(card.definition.as_str(), ability_id).is_none() {
        return Ok(None);
    }
    Ok(synthesized_intrinsic_mana_abilities(frame, card)?
        .into_iter()
        .find(|ability| ability.id == ability_id))
}

pub(super) fn is_crew_slot(slot_id: &str) -> bool {
    slot_id == CREW_SLOT
}

/// Closed activation-limit policy helper aligned with `ActivationUseLimit`
/// and extensible for twice-per-turn, your-turn, sorcery, combat, pre-attackers,
/// upkeep, and exhaust limits.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum ActivationLimitWindow {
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
            ActivationUseLimit::ExhaustOnce | ActivationUseLimit::OncePerObject => {
                Self::ExhaustOnce
            }
        }
    }
}

/// Note: for `ActivationLimitWindow::ExhaustOnce`, `uses_this_turn` alone does
/// not reflect `Card::PACKED_EXHAUST_USED` (per-object exhaust persists across
/// turns). Callers must also gate via `exhaust_activation_permitted` /
/// `state.activation_exhausted`.
pub(super) fn activation_limit_permits(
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

fn has_exhaust_once_limit(spec: &ActivationSpec) -> bool {
    spec.requirements
        .all_limits()
        .any(|limit| {
            matches!(
                limit,
                ActivationUseLimit::ExhaustOnce | ActivationUseLimit::OncePerObject
            )
        })
}

fn exhaust_activation_permitted(
    state: &State,
    schema_version: u16,
    source: ObjectRef,
    ability: &crate::game::artifacts::AbilityId,
    spec: &ActivationSpec,
) -> bool {
    !has_exhaust_once_limit(spec)
        || (schema_version >= 6 && !state.activation_exhausted(source, ability))
}

fn record_activation_usage(
    state: &mut State,
    schema_version: u16,
    source: ObjectRef,
    ability: &crate::game::artifacts::AbilityId,
    spec: &ActivationSpec,
    is_battlefield_loyalty: bool,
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
        state.record_exhaust_activation(source, ability)?;
        return Ok(());
    }
    let usage_cap = spec.requirements.usage_cap();
    if let Some(cap) = match (is_battlefield_loyalty, usage_cap) {
        (true, Some(cap)) => Some(cap.min(1)),
        (true, None) => Some(1),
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
        state.record_activation_use_with_limit(source, ability, cap)?;
    }
    Ok(())
}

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
    spec.cost.loyalty_delta.is_some()
        || spec
            .requirements
            .source_counter
            .is_some_and(|cost| cost.counter == CounterKind::Loyalty)
}

/// Exact loyalty counter removal amount for CR 606.4 negative loyalty costs.
/// Uses `unsigned_abs` so `i32::MIN` never overflows.
fn loyalty_removal_cost(spec: &ActivationSpec) -> u32 {
    match spec.cost.loyalty_delta {
        Some(delta) if delta < 0 => delta.unsigned_abs(),
        _ => 0,
    }
}

fn crew_candidates(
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
            candidates.push((reference, i64::from(power)));
        }
    }
    Ok(candidates)
}

fn can_crew(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    required_power: u32,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut total_positive = 0i64;
    for (_, power) in crew_candidates(&frame, actor, source)? {
        if power > 0 {
            total_positive = total_positive.saturating_add(power);
            if total_positive >= i64::from(required_power) {
                return Ok(true);
            }
        }
    }
    Ok(total_positive >= i64::from(required_power))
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
        let synthesized = synthesized_intrinsic_mana_ability(
            &CharacteristicRead::new(state, catalog),
            card,
            ability,
        )?
        .is_some();
        if !synthesized {
            return Ok(false);
        }
    }
    if !super::activation_requirements::limits_permit(
        state,
        card,
        ability,
        &spec.requirements,
        context,
    )? {
        return Ok(false);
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
            || damage_source_for_object(state, catalog, card.reference())
                .map_err(Error::from)?
                .is_none())
    {
        return Ok(false);
    }
    if state.synthetic_token_form(card.reference()).is_some() {
        return Ok(false);
    }
    let def = definition(catalog, card)?;
    if loyalty {
        if loyalty_used_this_turn(state, card, def) {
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
    if spec.cost.life_payment > 0
        && (catalog.schema_version() < 6
            || !can_pay_life(state, player.id, spec.cost.life_payment).map_err(Error::from)?)
    {
        return Ok(false);
    }
    if let Some(required_power) = spec.cost.crew_power {
        if !can_crew(state, catalog, player.id, card.reference(), required_power)? {
            return Ok(false);
        }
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
        if !super::activation_requirements::limits_permit(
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
        if spec.requirements.mana_self_damage.is_some() {
            return Ok(false);
        }
        // Off-battlefield sources cannot be tapped or sacrificed as activation costs.
        if spec.cost.tap_source || spec.cost.sacrifice_source {
            return Ok(false);
        }
        // `exile_source` requires schema-v6, a stack ability, and an owner zone that
        // admits `PaidDepartureKind::Exile` (`OwnGraveyard`, `GraveyardOwner`, `HandOwner`;
        // never `CyclingHand` discard or `ExileOwner`).
        if spec.cost.exile_source
            && (catalog.schema_version() < 6
                || !matches!(spec.result, ActivationResult::Stack)
                || !matches!(
                    spec.access,
                    ActivationAccess::OwnGraveyard
                        | ActivationAccess::GraveyardOwner
                        | ActivationAccess::HandOwner
                ))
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
                )
                || !can_pay_life(state, player.id, spec.cost.life_payment).map_err(Error::from)?)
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
        0,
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
    snow: u16,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::for_player(
        state,
        player,
        catalog,
        SpendScope::Other,
        Price::new(mana, 0).with_snow(snow),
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
    catalog: &Catalog,
    option: ActivationPriceOption,
    player: &Player,
) -> Result<bool, Error> {
    if option.snow != 0 && catalog.schema_version() < 6 {
        return Ok(false);
    }
    can_pay_life(state, player.id, option.life).map_err(Error::from)
}

fn selected_price(
    state: &State,
    catalog: &Catalog,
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
        if price_value(option) == *received && price_is_available(state, catalog, option, player)? {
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
    let expected_total = u64::from(price.mana.generic)
        + u64::from(price.snow)
        + price.mana.colored.into_iter().map(u64::from).sum::<u64>();
    if paid
        .mana_spent
        .iter()
        .zip(price.mana.colored)
        .any(|(&spent, fixed)| spent < u32::from(fixed))
        || paid.mana_spent.into_iter().map(u64::from).sum::<u64>() != expected_total
    {
        return Err(invalid());
    }
    if price.snow > 0
        && state.rules_profile().edition()
            == crate::game::rules_profile::RulesEdition::StateAuthority
    {
        let snow_spent: u64 = paid
            .spent_sources
            .iter()
            .filter(|portion| {
                portion.production_event.is_some_and(|event_id| {
                    crate::game::events::event_at(state, event_id).is_some_and(|event| {
                        matches!(
                            &event.kind,
                            EventKind::ManaProduced { snow: true, .. }
                                | EventKind::TriggeredManaProduced { snow: true, .. }
                        )
                    })
                })
            })
            .map(|portion| portion.amounts.into_iter().map(u64::from).sum::<u64>())
            .sum();
        if snow_spent < u64::from(price.snow) {
            return Err(invalid());
        }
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
        if let Some(choice) = choice {
            let paid = paid.ok_or_else(invalid)?;
            let has_announced_x_life = ability
                .costs
                .as_ref()
                .is_some_and(crate::game::artifacts::cost::CostSpec::has_announced_x_life);
            let is_flashback_spell = entry.object.kind == StackKind::Spell
                && paid.declaration.cast_method
                    == crate::game::artifacts::cast_permissions::CastMethod::Flashback;
            if !has_announced_x_life && !is_flashback_spell {
                return Err(invalid());
            }
            let base_required = paid
                .validate_life_payment_receipt(ability.costs.as_ref())
                .map_err(|_| invalid())?;
            let Some(event_id) = choice.life_payment else {
                return Err(invalid());
            };
            if event_id.0 == 0 || choice.option.0 != 0 {
                return Err(invalid());
            }
            if !is_flashback_spell && base_required == 0 {
                return Err(invalid());
            }
            if paid.payer != entry.object.controller {
                return Err(invalid());
            }
            if !entry
                .action_announcement
                .is_some_and(|announced| event_id.0 < announced.0)
            {
                return Err(invalid());
            }
            let observed = crate::game::events::event_at(state, event_id).and_then(|event| {
                match &event.kind {
                    EventKind::LifeChanged { seat, delta } if *seat == paid.payer && *delta < 0 => {
                        u32::try_from(-i64::from(*delta)).ok()
                    }
                    EventKind::LifeLost { seat, amount, .. } if *seat == paid.payer => {
                        Some(*amount)
                    }
                    _ => None,
                }
            });
            let Some(observed) = observed else {
                return Err(invalid());
            };
            if observed == 0 || observed > i32::MAX as u32 {
                return Err(invalid());
            }
            let matches_total = if has_announced_x_life && observed == base_required {
                base_required > 0
            } else if is_flashback_spell {
                // `validate_paid_activation_price` has no `Catalog` parameter, so
                // it cannot read `CastPermission::Flashback.life_payment` directly.
                // Allow a strictly positive excess above `base_required` here;
                // `validate_cast_method_receipt` -> `validate_flashback_life_payment_event`
                // enforces schema v6+ and exact equality against
                // `flashback_life + ability_fixed_life + ability_x_life`.
                observed > base_required
            } else {
                false
            };
            return if matches_total { Ok(()) } else { Err(invalid()) };
        }
        if let Some(paid) = paid {
            paid.validate_life_payment_receipt(ability.costs.as_ref())
                .map_err(|_| invalid())?;
        }
        return Ok(());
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
        if !price_is_available(state, catalog, choice, player)? {
            continue;
        }
        let window = window_for_price(
            state,
            player,
            catalog,
            card,
            spec,
            &choice.mana,
            choice.snow,
            discovered,
        )?;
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
    let choice = selected_price(state, catalog, spec, player, prefix)?;
    let mana = resolve_price_mana(spec, &choice);
    let snow = choice.map_or(0, |option| option.snow);
    window_for_price(state, player, catalog, card, spec, mana, snow, discovered)?.quote(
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
            let Some(mut choices) = modal_targets::offer_ability_targets(frame, context, ability)?
            else {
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
            if let Some(required_power) = spec.cost.crew_power {
                let candidates = crew_candidates(frame, player.id, card.reference())?;
                if candidates.is_empty()
                    || !can_crew(state, catalog, player.id, card.reference(), required_power)?
                {
                    return Ok(None);
                }
                let max = u16::try_from(candidates.len()).map_err(|_| {
                    Error::new(
                        ErrorCode::UnsupportedCapability,
                        "Too many simultaneous crew candidates",
                    )
                })?;
                choices.push(ChoiceSlot {
                    id: CREW_SLOT.into(),
                    min: 1,
                    max,
                    options: candidates
                        .into_iter()
                        .map(|(object, _)| ChoiceValue::CostObject { object })
                        .collect(),
                });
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

fn lookup_activation(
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
    if state.synthetic_token_form(card.reference()).is_some() {
        return Err(reject("Ability is no longer available"));
    }
    let def = definition(catalog, card)?;
    let ability = match def.abilities.iter().find(|ability| ability.id == ability_id) {
        Some(printed) => printed.clone(),
        None => synthesized_intrinsic_mana_ability(
            &CharacteristicRead::new(state, catalog),
            card,
            ability_id,
        )?
        .ok_or_else(|| reject("The activation no longer belongs to the source"))?,
    };
    let AbilityKind::Activated { activation: spec } = &ability.kind else {
        return Err(reject("The selected ability cannot be activated"));
    };
    let spec = spec.clone();
    if !available(state, catalog, player, card, &spec, &ability.id, Some(context))? {
        return Err(reject("The selected ability is no longer usable"));
    }
    Ok((def.id.clone(), ability, spec))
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
    let modes = available_mana_modes(state, catalog, player, source, output)?;
    let (mode, bundle) = read_mana_mode(player, &modes, selection)?;
    let paid_input = if spec.cost.costs_mana() {
        let funding = super::funding::discover(state, catalog, player)?;
        let plan = window(state, player, catalog, card, spec, &funding)?.plan(selection)?;
        Some(commit_payment(state, catalog, actor, plan)?)
    } else {
        None
    };
    if spec.cost.life_payment > 0 {
        pay_activation_life(state, catalog, actor, source, &ability.id, spec.cost.life_payment)?;
    }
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
    let event = produce(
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
        true,
    )?;
    if has_exhaust_once {
        state.record_exhaust_activation(source, &ability.id)?;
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
    let frame = CharacteristicRead::new(state, catalog);
    let (modes, targets, group) = modal_targets::declare_ability_targets(
        state,
        catalog,
        &frame,
        target_context,
        ability,
        &[],
        selection,
    )?;
    let mut declaration = super::object_payment::declare(
        &frame,
        actor,
        source,
        ability.costs.as_ref(),
        selection,
        super::declaration::Terms::default(),
    )?;
    if let Some(group) = group {
        declaration.target_groups = group.groups;
        declaration.damage_shares = group.shares;
    }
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
    let price = selected_price(state, catalog, spec, player, selection)?;
    let mana = resolve_price_mana(spec, &price);
    let snow = price.map_or(0, |option| option.snow);
    let plan = window_for_price(state, player, catalog, card, spec, mana, snow, &funding)?
        .plan(selection)?;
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
    if spec.cost.life_payment > 0 {
        pay_activation_life(state, catalog, actor, source, &ability.id, spec.cost.life_payment)?;
    }
    if let Some(required_power) = spec.cost.crew_power {
        let chosen: Vec<ObjectRef> = choice_values(selection, CREW_SLOT)
            .iter()
            .map(|value| match value {
                ChoiceValue::CostObject { object } => Ok(*object),
                _ => Err(reject("Expected an issued creature to tap for Crew")),
            })
            .collect::<Result<Vec<_>, Error>>()?;
        super::object_payment::validate_crew_tap(
            &CharacteristicRead::new(state, catalog),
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
                pay_selected_tap(state, catalog, object, actor, &ability.id, CostSlotId::SOURCE, occ)?;
            } else {
                state.set_tapped(object, true).map_err(Error::from)?;
            }
        }
    }
    let mut counter = super::activation_requirements::pay_source_counter(
        state,
        actor,
        source,
        &ability.id,
        spec.requirements.source_counter,
    )?;
    if let Some(delta) = spec.cost.loyalty_delta {
        if delta < 0 {
            let amount = delta.unsigned_abs();
            let exact = prepare_counter_payment(
                state,
                &PaidCounterRemoval {
                    payer: actor,
                    ability: ability.id.clone(),
                    slot: CostSlotId::SOURCE,
                    subject: source,
                    counter: CounterKind::Loyalty,
                    amount,
                },
            )?;
            let results = commit_counters(state, exact)?;
            let [actual] = results.as_slice() else {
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
                    removal: actual.event,
                });
            }
        } else if delta > 0 {
            let prepared = prepare_resolved_counters(
                state,
                vec![ResolvedCounterLeg {
                    object: source,
                    counter: CounterKind::Loyalty,
                    direction: CounterDirection::Place,
                    amount: delta as u32,
                    cause: None,
                }],
            )?;
            commit_counters(state, prepared)?;
        }
    }
    let is_battlefield_loyalty =
        spec.access == ActivationAccess::BattlefieldController && is_loyalty_ability(spec);
    record_activation_usage(
        state,
        catalog.schema_version(),
        source,
        &ability.id,
        spec,
        is_battlefield_loyalty,
    )?;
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
    let exiling = spec.cost.exile_source;
    let sacrificing = spec.cost.sacrifice_source;
    if !sacrificing && !exiling && !cycling {
        return Ok(None);
    }
    if exiling {
        if catalog.schema_version() < 6 {
            return Err(reject(
                "Exiling the source as a cost requires schema version 6",
            ));
        }
        if cycling || sacrificing {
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
    let (destination, operation) = if cycling {
        (Zone::Graveyard, PaidDepartureKind::Discard)
    } else if exiling {
        (Zone::Exile, PaidDepartureKind::Exile)
    } else {
        (Zone::Graveyard, PaidDepartureKind::Sacrifice)
    };
    let proposal = ZoneProposal::for_object(state, source, destination, None).map_err(Error::from)?;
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
    super::object_payment::commit_life_payments(
        state,
        catalog,
        actor,
        source,
        ability,
        &declaration,
    )?;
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
    let (card_id, ability, spec) =
        lookup_activation(state, catalog, actor, source, ability_id, context)?;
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
                    && !activation.cost.has_non_mana_payment()
                    && activation.requirements.is_empty()
                    && activation.spend_restriction.is_none()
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
            &selected.proposal_for_catalog(state, catalog, actor, input_spent),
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
        state.spend_mana_with_snow_receipt(
            actor,
            plan.spent,
            plan.restricted_spent,
            plan.snow_unrestricted,
            plan.snow_creature_only,
        )?
    } else if catalog.schema_version() >= 4 {
        state
            .spend_mana_with_snow(
                actor,
                plan.spent,
                plan.restricted_spent,
                plan.snow_unrestricted,
                plan.snow_creature_only,
            )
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::activation::ActivationCost;
    use crate::game::artifacts::ManaCost;

    fn zero_mana() -> ManaCost {
        ManaCost {
            generic: 0,
            colored: [0; 6],
        }
    }

    fn loyalty_spec(delta: i32) -> ActivationSpec {
        ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                mana: zero_mana(),
                tap_source: false,
                sacrifice_source: false,
                exile_source: false,
                life_payment: 0,
                loyalty_delta: Some(delta),
                crew_power: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: crate::game::artifacts::activation_requirements::ActivationRequirements::default(),
        }
    }

    #[test]
    fn loyalty_ability_and_removal_cost_handle_negative_zero_positive_and_min() {
        assert!(is_loyalty_ability(&loyalty_spec(1)));
        assert!(is_loyalty_ability(&loyalty_spec(0)));
        assert!(is_loyalty_ability(&loyalty_spec(-3)));
        assert_eq!(loyalty_removal_cost(&loyalty_spec(2)), 0);
        assert_eq!(loyalty_removal_cost(&loyalty_spec(0)), 0);
        assert_eq!(loyalty_removal_cost(&loyalty_spec(-3)), 3);
        assert_eq!(loyalty_removal_cost(&loyalty_spec(i32::MIN)), i32::MIN.unsigned_abs());
    }

    #[test]
    fn activation_limit_windows_enforce_turn_sorcery_combat_and_use_counts() {
        let own_main_empty = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };
        let opp_combat = PriorityContext {
            is_active_player: false,
            in_main_phase: false,
            stack_is_empty: true,
        };
        assert!(activation_limit_permits(ActivationLimitWindow::OncePerTurn, 0, Some(own_main_empty), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::OncePerTurn, 1, Some(own_main_empty), false));
        assert!(activation_limit_permits(ActivationLimitWindow::TwicePerTurn, 1, Some(own_main_empty), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::TwicePerTurn, 2, Some(own_main_empty), false));
        assert!(activation_limit_permits(ActivationLimitWindow::YourTurnOnly, 0, Some(own_main_empty), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::YourTurnOnly, 0, Some(opp_combat), true));
        assert!(activation_limit_permits(ActivationLimitWindow::SorceryOnly, 0, Some(own_main_empty), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::SorceryOnly, 0, Some(opp_combat), true));
        assert!(activation_limit_permits(ActivationLimitWindow::CombatOnly, 0, Some(opp_combat), true));
        assert!(!activation_limit_permits(ActivationLimitWindow::CombatOnly, 0, Some(own_main_empty), false));

        let own_upkeep = PriorityContext {
            is_active_player: true,
            in_main_phase: false,
            stack_is_empty: true,
        };
        assert_eq!(
            ActivationLimitWindow::from(ActivationUseLimit::YourTurnBeforeAttackers),
            ActivationLimitWindow::YourTurnBeforeAttackers
        );
        assert!(activation_limit_permits(ActivationLimitWindow::YourTurnBeforeAttackers, 0, Some(own_main_empty), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::YourTurnBeforeAttackers, 0, Some(own_main_empty), true));
        assert!(!activation_limit_permits(ActivationLimitWindow::YourTurnBeforeAttackers, 0, Some(opp_combat), false));

        assert_eq!(
            ActivationLimitWindow::from(ActivationUseLimit::YourUpkeepOnly),
            ActivationLimitWindow::YourUpkeepOnly
        );
        assert!(activation_limit_permits(ActivationLimitWindow::YourUpkeepOnly, 0, Some(own_upkeep), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::YourUpkeepOnly, 0, Some(own_main_empty), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::YourUpkeepOnly, 0, Some(own_upkeep), true));
        assert!(!activation_limit_permits(ActivationLimitWindow::YourUpkeepOnly, 0, Some(opp_combat), false));

        assert_eq!(
            ActivationLimitWindow::from(ActivationUseLimit::ExhaustOnce),
            ActivationLimitWindow::ExhaustOnce
        );
        assert!(activation_limit_permits(ActivationLimitWindow::ExhaustOnce, 0, Some(own_main_empty), false));
        assert!(!activation_limit_permits(ActivationLimitWindow::ExhaustOnce, 1, Some(own_main_empty), false));
    }

    #[test]
    fn exhaust_once_records_packed_sentinel_persists_roundtrip_and_resets_on_zone_change() {
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::state::{FixtureCard, GameConfig, ObjectKind};

        let mut exhaust_spec = loyalty_spec(0);
        exhaust_spec.cost.loyalty_delta = None;
        exhaust_spec.requirements = ActivationRequirements {
            limit: Some(ActivationUseLimit::ExhaustOnce),
            ..ActivationRequirements::default()
        };
        assert!(has_exhaust_once_limit(&exhaust_spec));

        let mut extra_exhaust_spec = loyalty_spec(0);
        extra_exhaust_spec.cost.loyalty_delta = None;
        extra_exhaust_spec.requirements = ActivationRequirements {
            limit: Some(ActivationUseLimit::YourTurnOnly),
            extra_limits: vec![ActivationUseLimit::ExhaustOnce],
            ..ActivationRequirements::default()
        };
        assert!(has_exhaust_once_limit(&extra_exhaust_spec));

        let mut turn_spec = loyalty_spec(0);
        turn_spec.cost.loyalty_delta = None;
        turn_spec.requirements = ActivationRequirements {
            limit: Some(ActivationUseLimit::OncePerTurn),
            ..ActivationRequirements::default()
        };
        assert!(!has_exhaust_once_limit(&turn_spec));

        let mut state = State::empty(
            "exhaust-once-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 20), ("p1".into(), 20)],
        )
        .expect("empty state");
        let permanent = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-exhaust-card".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert permanent");
        let ability_id = "exhaust-ability".to_string();

        // ExhaustOnce requires schema version 6+ (matching snapshot validation).
        assert!(!exhaust_activation_permitted(
            &state,
            5,
            permanent,
            &ability_id,
            &exhaust_spec,
        ));
        assert!(record_activation_usage(
            &mut state,
            5,
            permanent,
            &ability_id,
            &exhaust_spec,
            false,
        )
        .is_err());
        assert!(!state.activation_exhausted(permanent, &ability_id));

        // Permitted on schema v6 before use; recording writes PACKED_EXHAUST_USED
        // (not a turn-scoped count).
        assert!(exhaust_activation_permitted(
            &state,
            6,
            permanent,
            &ability_id,
            &exhaust_spec,
        ));
        record_activation_usage(
            &mut state,
            6,
            permanent,
            &ability_id,
            &exhaust_spec,
            false,
        )
        .expect("record exhaust");
        assert!(state.activation_exhausted(permanent, &ability_id));
        assert_eq!(state.activation_uses_this_turn(permanent, &ability_id), 0);
        assert!(!exhaust_activation_permitted(
            &state,
            6,
            permanent,
            &ability_id,
            &exhaust_spec,
        ));
        assert!(record_activation_usage(
            &mut state,
            6,
            permanent,
            &ability_id,
            &exhaust_spec,
            false,
        )
        .is_err());

        // Save/reopen round-trip preserves per-object exhaust state.
        let encoded = serde_json::to_string(&state).expect("serialize state");
        let reopened: State = serde_json::from_str(&encoded).expect("deserialize state");
        assert!(reopened.activation_exhausted(permanent, &ability_id));
        assert!(!exhaust_activation_permitted(
            &reopened,
            6,
            permanent,
            &ability_id,
            &exhaust_spec,
        ));

        // Zone change creates a new incarnation and resets exhaust state.
        let grave = state
            .move_object(permanent, Zone::Graveyard, None)
            .expect("move to graveyard");
        let returned = state
            .move_object(grave, Zone::Battlefield, Some(SeatId(0)))
            .expect("return to battlefield");
        assert!(!state.activation_exhausted(returned, &ability_id));
        assert!(exhaust_activation_permitted(
            &state,
            6,
            returned,
            &ability_id,
            &exhaust_spec,
        ));
        record_activation_usage(
            &mut state,
            6,
            returned,
            &ability_id,
            &exhaust_spec,
            false,
        )
        .expect("record exhaust on new incarnation");
        assert!(state.activation_exhausted(returned, &ability_id));
    }

    #[test]
    fn cr_305_6_synthesized_intrinsic_mana_for_add_basic_land_types_and_ability_loss() {
        use crate::game::artifacts::continuous::{
            AttachedFormChange, ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
        use crate::game::artifacts::{
            AuraEnchant, CardDefinition, CardProvenance, fixture_ability, fixture_catalog,
            fixture_catalog_v6,
        };
        use crate::game::layers::Modifier;
        use crate::game::state::{FixtureCard, GameConfig, ObjectKind};

        let prov = || CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        };
        let spell_ab = |id: &str, targets: Vec<crate::game::artifacts::TargetRequirement>| {
            fixture_ability(
                format!("{id}:fixture:spell"),
                AbilityKind::Spell,
                targets,
                Vec::new(),
            )
        };
        let make_form_ability =
            |id: &str, recipients: RecipientBinding, form_changes: Vec<AttachedFormChange>| {
                fixture_ability(
                    id.to_string(),
                    AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            base: ContinuousModifier {
                                recipients,
                                modifier: Modifier {
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: Vec::new(),
                            form: None,
                            form_changes,
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                )
            };
        let cost_2 = || {
            Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            })
        };
        let tap_fixed_mana = |id: &str, bundle: ManaBundle| {
            fixture_ability(
                id.to_string(),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: true,
                            sacrifice_source: false,
                            exile_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )
        };
        let insert_bf = |state: &mut State, def_id: &str, owner: SeatId| {
            state
                .insert_card(
                    FixtureCard {
                        definition: def_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .expect("insert permanent")
        };

        let ashaya_id = "94000000-0000-0000-0000-000000000001";
        let stormtide_id = "94000000-0000-0000-0000-000000000002";
        let omen_id = "94000000-0000-0000-0000-000000000003";
        let wastes_id = "94000000-0000-0000-0000-000000000004";
        let bear_id = "94000000-0000-0000-0000-000000000005";
        let presence_id = "94000000-0000-0000-0000-000000000006";
        let forest_id = "94000000-0000-0000-0000-000000000007";
        let lose_abilities_id = "94000000-0000-0000-0000-000000000008";

        let ashaya = CardDefinition {
            id: ashaya_id.into(),
            name: "Ashaya".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: true,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["Elemental".into()],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: cost_2(),
            aura_enchant: None,
            abilities: vec![
                spell_ab(ashaya_id, Vec::new()),
                make_form_ability(
                    "94000000-0000-0000-0000-000000000001:static:front:n1",
                    RecipientBinding::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            token: Some(false),
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![
                        AttachedFormChange::AddCardType {
                            card_type: CardType::Land,
                        },
                        AttachedFormChange::AddBasicLandTypes {
                            basic_types: vec![BasicLandType::Forest],
                        },
                    ],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
        };
        let stormtide = CardDefinition {
            id: stormtide_id.into(),
            name: "Stormtide".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["Leviathan".into()],
            power: Some(8),
            toughness: Some(8),
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Blue],
            colors: vec![ManaColor::Blue],
            mana_cost: cost_2(),
            aura_enchant: None,
            abilities: vec![
                spell_ab(stormtide_id, Vec::new()),
                make_form_ability(
                    "94000000-0000-0000-0000-000000000002:static:front:n1",
                    RecipientBinding::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![BasicLandType::Island],
                    }],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
        };
        let omen = CardDefinition {
            id: omen_id.into(),
            name: "Dryad Omen".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: cost_2(),
            aura_enchant: None,
            abilities: vec![
                spell_ab(omen_id, Vec::new()),
                make_form_ability(
                    "94000000-0000-0000-0000-000000000003:static:front:n1",
                    RecipientBinding::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![
                            BasicLandType::Forest,
                            BasicLandType::Island,
                            BasicLandType::Mountain,
                            BasicLandType::Plains,
                            BasicLandType::Swamp,
                        ],
                    }],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
        };
        let wastes = CardDefinition {
            id: wastes_id.into(),
            name: "Desert Wastes".into(),
            card_types: vec![CardType::Land],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["desert".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: Vec::new(),
            colors: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![tap_fixed_mana(
                "94000000-0000-0000-0000-000000000004:mana",
                [0, 0, 0, 0, 0, 1],
            )],
            source: prov(),
            saga_final_chapter: None,
        };
        let bear = CardDefinition {
            id: bear_id.into(),
            name: "Grizzly".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: cost_2(),
            aura_enchant: None,
            abilities: vec![spell_ab(bear_id, Vec::new())],
            source: prov(),
            saga_final_chapter: None,
        };
        let enchant_land = AuraEnchant {
            ability: "94000000-0000-0000-0000-000000000006:static:front:n1".into(),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let presence = CardDefinition {
            id: presence_id.into(),
            name: "Presence".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: cost_2(),
            aura_enchant: Some(enchant_land.clone()),
            abilities: vec![
                spell_ab(presence_id, vec![enchant_land.target_requirement()]),
                make_form_ability(
                    "94000000-0000-0000-0000-000000000006:static:front:n2",
                    RecipientBinding::AttachedObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![BasicLandType::Swamp, BasicLandType::Mountain],
                    }],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
        };
        let forest = CardDefinition {
            id: forest_id.into(),
            name: "Printed Forest".into(),
            card_types: vec![CardType::Land],
            world: false,
            legendary: false,
            snow: false,
            basic: true,
            token: false,
            subtypes: vec!["forest".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![tap_fixed_mana(
                "94000000-0000-0000-0000-000000000007:mana",
                [0, 0, 0, 0, 1, 0],
            )],
            source: prov(),
            saga_final_chapter: None,
        };
        let enchant_any_perm = AuraEnchant {
            ability: "94000000-0000-0000-0000-000000000008:static:front:n1".into(),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let lose_abilities = CardDefinition {
            id: lose_abilities_id.into(),
            name: "Blanking Aura".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Blue],
            colors: vec![ManaColor::Blue],
            mana_cost: cost_2(),
            aura_enchant: Some(enchant_any_perm.clone()),
            abilities: vec![
                spell_ab(lose_abilities_id, vec![enchant_any_perm.target_requirement()]),
                make_form_ability(
                    "94000000-0000-0000-0000-000000000008:static:front:n2",
                    RecipientBinding::AttachedObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![AttachedFormChange::RemoveAllAbilities],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
        };

        assert_eq!(
            parse_intrinsic_mana_ability_id(
                wastes_id,
                &intrinsic_mana_ability_id(wastes_id, BasicLandType::Island)
            ),
            Some(BasicLandType::Island)
        );
        assert_eq!(
            parse_intrinsic_mana_ability_id(
                forest_id,
                &intrinsic_mana_ability_id(wastes_id, BasicLandType::Island)
            ),
            None
        );
        assert_eq!(
            parse_intrinsic_mana_ability_id(wastes_id, &format!("{wastes_id}{INTRINSIC_MANA_INFIX}desert")),
            None
        );

        let v6 = fixture_catalog_v6(vec![
            ashaya,
            stormtide,
            omen,
            wastes.clone(),
            bear,
            presence,
            forest,
            lose_abilities,
        ])
        .expect("v6 catalog");
        let v3 = fixture_catalog(vec![wastes]).expect("v3 catalog");
        let ctx = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };
        let ids = |items: &[AbilityDefinition]| -> Vec<String> {
            items.iter().map(|a| a.id.clone()).collect()
        };

        let mut state = State::empty(
            "cr-305-6-intrinsic".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("A".into(), 40), ("B".into(), 40)],
        )
        .expect("empty state");
        let a_wastes = insert_bf(&mut state, wastes_id, SeatId(0));
        let b_wastes = insert_bf(&mut state, wastes_id, SeatId(1));
        let a_forest = insert_bf(&mut state, forest_id, SeatId(0));
        let a_bear = insert_bf(&mut state, bear_id, SeatId(0));
        let a_token = state
            .insert_card(
                FixtureCard {
                    definition: bear_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Token,
            )
            .expect("insert token");

        // Adjacent reject: non-basic land subtype ("desert") and plain creature synthesize nothing.
        {
            let frame = CharacteristicRead::new(&state, &v6);
            assert!(
                synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                    .unwrap()
                    .is_empty()
            );
            assert!(
                synthesized_intrinsic_mana_abilities(&frame, state.object(a_bear).unwrap())
                    .unwrap()
                    .is_empty()
            );
            assert!(
                synthesized_intrinsic_mana_abilities(&frame, state.object(a_forest).unwrap())
                    .unwrap()
                    .is_empty()
            );
        }

        // Stormtide Leviathan grants Island to all lands; Wastes synthesizes {T}: Add {U}.
        let a_stormtide = insert_bf(&mut state, stormtide_id, SeatId(0));
        let island_id = intrinsic_mana_ability_id(wastes_id, BasicLandType::Island);
        let mountain_id = intrinsic_mana_ability_id(wastes_id, BasicLandType::Mountain);
        {
            let frame = CharacteristicRead::new(&state, &v6);
            assert_eq!(
                ids(&synthesized_intrinsic_mana_abilities(
                    &frame,
                    state.object(a_wastes).unwrap()
                )
                .unwrap()),
                vec![island_id.clone()]
            );
            assert_eq!(
                ids(&synthesized_intrinsic_mana_abilities(
                    &frame,
                    state.object(b_wastes).unwrap()
                )
                .unwrap()),
                vec![island_id.clone()]
            );
            // Schema v3 fails closed.
            let frame_v3 = CharacteristicRead::new(&state, &v3);
            assert!(
                synthesized_intrinsic_mana_abilities(&frame_v3, state.object(a_wastes).unwrap())
                    .unwrap()
                    .is_empty()
            );
        }
        let (_, looked_up, looked_up_spec) =
            lookup_activation(&state, &v6, SeatId(0), a_wastes, &island_id, ctx)
                .expect("synthesized island mana resolves");
        assert_eq!(looked_up.id, island_id);
        assert_eq!(
            looked_up_spec.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0]))
        );
        assert!(lookup_activation(&state, &v6, SeatId(0), a_wastes, &mountain_id, ctx).is_err());

        // Ability-loss removal on the grantor (Stormtide) removes Island from Wastes.
        let grantor_blank = insert_bf(&mut state, lose_abilities_id, SeatId(1));
        state
            .attach_to_object(grantor_blank, a_stormtide)
            .expect("attach blank to stormtide");
        {
            let frame = CharacteristicRead::new(&state, &v6);
            assert!(
                synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                    .unwrap()
                    .is_empty()
            );
        }
        assert!(lookup_activation(&state, &v6, SeatId(0), a_wastes, &island_id, ctx).is_err());

        // Move grantor blank away via zone change so Stormtide applies again, then add
        // Ashaya, Dryad Omen (controller A), and Nylea's Presence (attached to B's Wastes).
        state
            .move_object(grantor_blank, Zone::Graveyard, None)
            .expect("remove blank from stormtide");
        let _a_ashaya = insert_bf(&mut state, ashaya_id, SeatId(0));
        let _a_omen = insert_bf(&mut state, omen_id, SeatId(0));
        let b_presence = insert_bf(&mut state, presence_id, SeatId(1));
        state
            .attach_to_object(b_presence, b_wastes)
            .expect("attach presence to b_wastes");

        let frame = CharacteristicRead::new(&state, &v6);
        // A's Wastes: all 5 basic land types in canonical WUBRG order.
        assert_eq!(
            ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                .unwrap()),
            vec![
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Plains),
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Island),
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Swamp),
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Mountain),
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Forest),
            ]
        );
        // A's printed Forest skips forest (no duplicate {T}: Add {G}) and synthesizes W/U/B/R.
        assert_eq!(
            ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(a_forest).unwrap())
                .unwrap()),
            vec![
                intrinsic_mana_ability_id(forest_id, BasicLandType::Plains),
                intrinsic_mana_ability_id(forest_id, BasicLandType::Island),
                intrinsic_mana_ability_id(forest_id, BasicLandType::Swamp),
                intrinsic_mana_ability_id(forest_id, BasicLandType::Mountain),
            ]
        );
        // B's enchanted Wastes: Island (Stormtide) + Swamp & Mountain (Presence), not Plains/Forest.
        assert_eq!(
            ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(b_wastes).unwrap())
                .unwrap()),
            vec![
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Island),
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Swamp),
                intrinsic_mana_ability_id(wastes_id, BasicLandType::Mountain),
            ]
        );
        // A's nontoken Bear gets Land + Forest (Ashaya) + all 5 basics (Omen).
        assert_eq!(
            ids(&synthesized_intrinsic_mana_abilities(&frame, state.object(a_bear).unwrap())
                .unwrap()),
            vec![
                intrinsic_mana_ability_id(bear_id, BasicLandType::Plains),
                intrinsic_mana_ability_id(bear_id, BasicLandType::Island),
                intrinsic_mana_ability_id(bear_id, BasicLandType::Swamp),
                intrinsic_mana_ability_id(bear_id, BasicLandType::Mountain),
                intrinsic_mana_ability_id(bear_id, BasicLandType::Forest),
            ]
        );
        // Adjacent reject: token Bear does NOT gain Land under Ashaya.
        assert!(
            synthesized_intrinsic_mana_abilities(&frame, state.object(a_token).unwrap())
                .unwrap()
                .is_empty()
        );
        drop(frame);

        // Ability-loss removal directly on A's Wastes suppresses all synthesized intrinsic mana.
        let land_blank = insert_bf(&mut state, lose_abilities_id, SeatId(1));
        state
            .attach_to_object(land_blank, a_wastes)
            .expect("attach blank to a_wastes");
        {
            let frame = CharacteristicRead::new(&state, &v6);
            assert!(
                synthesized_intrinsic_mana_abilities(&frame, state.object(a_wastes).unwrap())
                    .unwrap()
                    .is_empty()
            );
        }
        assert!(lookup_activation(&state, &v6, SeatId(0), a_wastes, &island_id, ctx).is_err());
    }

    #[test]
    fn graveyard_exile_source_cost_payment_and_adjacent_rejects() {
        use crate::game::artifacts::{
            CardDefinition, CardProvenance, fixture_ability, fixture_catalog, fixture_catalog_v6,
        };
        use crate::game::events::paid_departure;
        use crate::game::state::{FixtureCard, GameConfig, ObjectKind};

        let card_id = "95000000-0000-0000-0000-000000000001";
        let def = CardDefinition {
            id: card_id.into(),
            name: "Grave Exile Fixture".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["zombie".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Black],
            colors: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{card_id}:fixture:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: "a".repeat(64),
                rulings_source_hash: "b".repeat(64),
                card_program_fingerprint: "c".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let v6 = fixture_catalog_v6(vec![def.clone()]).expect("v6 catalog");
        let v3 = fixture_catalog(vec![def]).expect("v3 catalog");
        let ctx = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };
        let empty_selection = Selection { choices: Vec::new() };

        for access in [ActivationAccess::OwnGraveyard, ActivationAccess::GraveyardOwner] {
            let mut state = State::empty(
                "graveyard-exile-source".into(),
                1,
                SeatId(0),
                GameConfig::default(),
                [("p0".into(), 20), ("p1".into(), 20)],
            )
            .expect("empty state");
            let grave_card = state
                .insert_card(
                    FixtureCard {
                        definition: card_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Graveyard,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .expect("insert graveyard card");
            let spec = ActivationSpec {
                access,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: zero_mana(),
                    tap_source: false,
                    sacrifice_source: false,
                    exile_source: true,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            let ability = fixture_ability(
                format!("{card_id}:gy-exile"),
                AbilityKind::Activated {
                    activation: spec.clone(),
                },
                Vec::new(),
                Vec::new(),
            );
            let p0 = live_player(&state, SeatId(0)).unwrap();
            let p1 = live_player(&state, SeatId(1)).unwrap();
            let card_ref = state.object(grave_card).unwrap();

            assert!(available(&state, &v6, p0, card_ref, &spec, &ability.id, Some(ctx)).unwrap());
            // Adjacent rejects: opponent, pre-v6, tap/sacrifice, combined exile+sacrifice, mana result.
            assert!(!available(&state, &v6, p1, card_ref, &spec, &ability.id, Some(ctx)).unwrap());
            assert!(!available(&state, &v3, p0, card_ref, &spec, &ability.id, Some(ctx)).unwrap());

            let mut exile_and_sac = spec.clone();
            exile_and_sac.cost.sacrifice_source = true;
            assert!(
                !available(&state, &v6, p0, card_ref, &exile_and_sac, &ability.id, Some(ctx))
                    .unwrap()
            );
            let mut tap_gy = spec.clone();
            tap_gy.cost.exile_source = false;
            tap_gy.cost.tap_source = true;
            assert!(!available(&state, &v6, p0, card_ref, &tap_gy, &ability.id, Some(ctx)).unwrap());
            let mut sac_gy = spec.clone();
            sac_gy.cost.exile_source = false;
            sac_gy.cost.sacrifice_source = true;
            assert!(!available(&state, &v6, p0, card_ref, &sac_gy, &ability.id, Some(ctx)).unwrap());
            let mut mana_exile = spec.clone();
            mana_exile.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]));
            assert!(
                !available(&state, &v6, p0, card_ref, &mana_exile, &ability.id, Some(ctx)).unwrap()
            );
            let mut cycling_exile = spec.clone();
            cycling_exile.access = ActivationAccess::CyclingHand;
            let mut exile_owner_exile = spec.clone();
            exile_owner_exile.access = ActivationAccess::ExileOwner;

            assert!(
                commit_source_departure(
                    &mut state,
                    &v3,
                    SeatId(0),
                    grave_card,
                    &ability,
                    &spec,
                    &DepartureDemand::default(),
                )
                .is_err()
            );
            assert!(
                commit_source_departure(
                    &mut state,
                    &v6,
                    SeatId(0),
                    grave_card,
                    &ability,
                    &exile_and_sac,
                    &DepartureDemand::default(),
                )
                .is_err()
            );
            assert!(
                commit_source_departure(
                    &mut state,
                    &v6,
                    SeatId(0),
                    grave_card,
                    &ability,
                    &cycling_exile,
                    &DepartureDemand::default(),
                )
                .is_err()
            );
            assert!(
                commit_source_departure(
                    &mut state,
                    &v6,
                    SeatId(0),
                    grave_card,
                    &ability,
                    &exile_owner_exile,
                    &DepartureDemand::default(),
                )
                .is_err()
            );

            // Commit the stack activation and verify the exile receipt is preserved verbatim.
            let outcome = activate_stack(
                &mut state,
                &v6,
                SeatId(0),
                grave_card,
                card_id.into(),
                &ability,
                &spec,
                &empty_selection,
            )
            .expect("graveyard exile_source activation succeeds");
            assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 0);
            assert_eq!(state.objects_in(SeatId(0), Zone::Exile).len(), 1);
            let stack_obj = outcome.stack.expect("stack object created");
            assert_eq!(stack_obj.kind, StackKind::ActivatedAbility);
            assert_eq!(stack_obj.source, Some(grave_card));
            let paid = outcome.paid_cost.expect("paid cost receipt created");
            let source_payment = paid.source_payment.expect("exile source receipt preserved");
            assert_eq!(source_payment.slot, CostSlotId::SOURCE);
            assert_eq!(source_payment.occurrence, 0);
            assert_eq!(source_payment.object, grave_card);
            assert!(!source_payment.tap_paid);
            let departure = paid_departure(
                &state,
                grave_card,
                source_payment.departure_event,
                SeatId(0),
                &ability.id,
                CostSlotId::SOURCE,
                PaidDepartureKind::Exile,
            )
            .expect("authoritative exile departure receipt recorded");
            assert_eq!(departure.before.origin, Zone::Graveyard);
            assert_eq!(departure.destination, Zone::Exile);
        }
    }

    #[test]
    fn flashback_life_payment_receipt_validation_and_non_flashback_rejects() {
        use crate::game::artifacts::activation_requirements::PriceOptionId;
        use crate::game::artifacts::cast_permissions::CastMethod;
        use crate::game::artifacts::cost::{CostDeclaration, CostSpec, ObjectCost};
        use crate::game::artifacts::fixture_ability;
        use crate::game::events::{DamageKeywords, DamageSource, EventId, SourceColors, TriggerContext, emit};
        use crate::game::scheduler::StackEntry;
        use crate::game::state::{FixtureCard, GameConfig, ObjectKind, StackId};

        let card_id = "95000000-0000-0000-0000-000000000002";
        let mut state = State::empty(
            "flashback-life-price-validation".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 20), ("p1".into(), 20)],
        )
        .expect("empty state");
        let source = state
            .insert_card(
                FixtureCard {
                    definition: card_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Stack,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert spell");
        let life_changed = emit(
            &mut state,
            EventKind::LifeChanged {
                seat: SeatId(0),
                delta: -3,
            },
        )
        .expect("emit life changed");
        let life_lost = emit(
            &mut state,
            EventKind::LifeLost {
                seat: SeatId(0),
                amount: 3,
                source: DamageSource {
                    object: Some(source),
                    controller: SeatId(0),
                    keywords: DamageKeywords {
                        lifelink: false,
                        deathtouch: false,
                        infect: false,
                        wither: false,
                        toxic: 0,
                        commander: None,
                        prevention_prohibited: false,
                    },
                    colors: SourceColors::default(),
                    protection_creature: None,
                },
            },
        )
        .expect("emit life lost");
        let wrong_actor = emit(
            &mut state,
            EventKind::LifeChanged {
                seat: SeatId(1),
                delta: -3,
            },
        )
        .expect("emit wrong actor");
        let zero_delta = emit(
            &mut state,
            EventKind::LifeChanged {
                seat: SeatId(0),
                delta: 0,
            },
        )
        .expect("emit zero delta");
        let positive_delta = emit(
            &mut state,
            EventKind::LifeChanged {
                seat: SeatId(0),
                delta: 3,
            },
        )
        .expect("emit positive delta");
        let min_delta = emit(
            &mut state,
            EventKind::LifeChanged {
                seat: SeatId(0),
                delta: i32::MIN,
            },
        )
        .expect("emit min delta");
        let entry_life = emit(
            &mut state,
            EventKind::EntryLifePaid {
                seat: SeatId(0),
                amount: 3,
            },
        )
        .expect("emit entry life paid");
        let announced = EventId(entry_life.0 + 1);

        let spell_ability = fixture_ability(
            format!("{card_id}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            Vec::new(),
        );
        let make_entry = |cast_method: CastMethod,
                          kind: StackKind,
                          controller: SeatId,
                          payer: SeatId,
                          announced_x: Option<u32>,
                          action_announcement: Option<EventId>,
                          choice: Option<PaidActivationPrice>| StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: Some(PaidCostReceipt {
                payer,
                announced_source: source,
                ability: spell_ability.id.clone(),
                declaration: CostDeclaration {
                    cast_method,
                    announced_x,
                    ..CostDeclaration::default()
                },
                mana_spent: [0; 6],
                spent_sources: Vec::new(),
                default_destination: Some(Zone::Graveyard),
                intrinsic_counter_prohibition: false,
                objects: Vec::new(),
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: choice,
                granted_play: None,
            }),
            action_announcement,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: StackObject {
                controller,
                kind,
                source: Some(source),
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(spell_ability.id.clone()),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: false,
        };
        let price = |id: Option<EventId>| {
            Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: id,
            })
        };

        // Positive Flashback life payments (LifeChanged and LifeLost) pass.
        assert!(
            validate_paid_activation_price(
                &state,
                &make_entry(
                    CastMethod::Flashback,
                    StackKind::Spell,
                    SeatId(0),
                    SeatId(0),
                    None,
                    Some(announced),
                    price(Some(life_changed)),
                ),
                &spell_ability,
            )
            .is_ok()
        );
        assert!(
            validate_paid_activation_price(
                &state,
                &make_entry(
                    CastMethod::Flashback,
                    StackKind::Spell,
                    SeatId(0),
                    SeatId(0),
                    None,
                    Some(announced),
                    price(Some(life_lost)),
                ),
                &spell_ability,
            )
            .is_ok()
        );

        // Non-Flashback spells and non-spell stack entries stay strictly rejected.
        assert!(
            validate_paid_activation_price(
                &state,
                &make_entry(
                    CastMethod::Printed,
                    StackKind::Spell,
                    SeatId(0),
                    SeatId(0),
                    None,
                    Some(announced),
                    price(Some(life_changed)),
                ),
                &spell_ability,
            )
            .is_err()
        );
        assert!(
            validate_paid_activation_price(
                &state,
                &make_entry(
                    CastMethod::Flashback,
                    StackKind::TriggeredAbility,
                    SeatId(0),
                    SeatId(0),
                    None,
                    Some(announced),
                    price(Some(life_changed)),
                ),
                &spell_ability,
            )
            .is_err()
        );

        // Reject missing event, nonzero option, late/missing announcement, wrong actor,
        // non-negative/overflowing deltas, and wrong event kinds.
        for bad_entry in [
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(None)),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(EventId(0)))),
            make_entry(
                CastMethod::Flashback,
                StackKind::Spell,
                SeatId(0),
                SeatId(0),
                None,
                Some(announced),
                Some(PaidActivationPrice {
                    option: PriceOptionId(1),
                    life_payment: Some(life_changed),
                }),
            ),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, None, price(Some(life_changed))),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(life_changed), price(Some(life_changed))),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(1), None, Some(announced), price(Some(wrong_actor))),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(wrong_actor))),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(zero_delta))),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(positive_delta))),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(min_delta))),
            make_entry(CastMethod::Flashback, StackKind::Spell, SeatId(0), SeatId(0), None, Some(announced), price(Some(entry_life))),
        ] {
            assert!(validate_paid_activation_price(&state, &bad_entry, &spell_ability).is_err());
        }

        // Flashback combined with AnnouncedXLife requires observed > base_required
        // (or == base_required when flashback_life == 0), while non-Flashback keeps exact equality.
        let mut x_ability = spell_ability.clone();
        x_ability.costs = Some(CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
        });
        assert!(
            validate_paid_activation_price(
                &state,
                &make_entry(
                    CastMethod::Flashback,
                    StackKind::Spell,
                    SeatId(0),
                    SeatId(0),
                    Some(2),
                    Some(announced),
                    price(Some(life_changed)),
                ),
                &x_ability,
            )
            .is_ok()
        );
        assert!(
            validate_paid_activation_price(
                &state,
                &make_entry(
                    CastMethod::Printed,
                    StackKind::Spell,
                    SeatId(0),
                    SeatId(0),
                    Some(2),
                    Some(announced),
                    price(Some(life_changed)),
                ),
                &x_ability,
            )
            .is_err()
        );
        assert!(
            validate_paid_activation_price(
                &state,
                &make_entry(
                    CastMethod::Printed,
                    StackKind::Spell,
                    SeatId(0),
                    SeatId(0),
                    Some(3),
                    Some(announced),
                    price(Some(life_changed)),
                ),
                &x_ability,
            )
            .is_ok()
        );
    }
}
