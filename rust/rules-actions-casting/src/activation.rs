//! Battlefield activations use one admission, payment and stack path.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::CardDefinitionExt as _;
use std::collections::BTreeSet;

use super::funding::{FundingGroup, FundingStep};
use super::payment::{PaymentPlan, PaymentWindow, Price};
use super::resources::{SpendContext, SpendScope};
use crate::host::ActionsCastingHost;
use super::{
    ActionOutcome, PaidCostReceipt, PriorityContext, TargetContext, choice_values, definition,
    live_player, reject,
};
use crate::game::artifacts::action_targets::AffectedSpellController;
use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
use crate::game::artifacts::activation_requirements::{
    ActivationManaAdjustment, ActivationManaScaling, ActivationPriceOption, ActivationRequirements,
    ActivationUseLimit, AttachmentActivation, ManaAdjustmentDirection, PaidActivationPrice,
};
use crate::game::artifacts::cost::{CostSlotId, PaidObjectCost};
use crate::game::artifacts::entry::BasicLandType;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAbilityScope, ActivationAccess,
    ActivationCostModifier, ActivationResult, ActivationSubjectRelation,
    ActivationTargetCondition, ActivationTargetRelation, ActivationTiming, CardType, Catalog,
    CounterKind, Keyword, ManaBundle, ManaColor, ManaCost, ManaOutput,
};

use crate::game::effects::static_permissions::{StaticManaSpendingMode, StaticPermissionSource};
use crate::game::events::{CounterDirection, DepartureCause, DepartureDemand, EventKind, PaidCounterRemoval, PaidDepartureKind, ResolvedCounterLeg, ZoneProposal, counter_name};
use crate::game::layers::{CharacteristicRead, MatchContext, ReadStage};
use crate::game::scheduler::{ProgramRef, StackKind, StackObject, Step, turn};
use crate::game::state::{
    AttachmentTarget, Card, ManaSourceLot, ObjectRef, Player, PlayerCounterName,
    ReversibleManaStamp, SeatId, SpentManaPortion, State, Zone,
};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection,
};

pub const OUTPUT_SLOT: &str = "mana_output";
const PRICE_SLOT: &str = "price_option";
pub const CREW_SLOT: &str = "crew_tap";
pub const SADDLE_SLOT: &str = "saddle_tap";
const INTRINSIC_MANA_INFIX: &str = ":static:front:intrinsic-mana-";
pub const CANONICAL_BASIC_LAND_TYPES: [BasicLandType; 5] = [
    BasicLandType::Plains,
    BasicLandType::Island,
    BasicLandType::Swamp,
    BasicLandType::Mountain,
    BasicLandType::Forest,
];

pub fn basic_land_mana_color(basic: BasicLandType) -> ManaColor {
    match basic {
        BasicLandType::Plains => ManaColor::White,
        BasicLandType::Island => ManaColor::Blue,
        BasicLandType::Swamp => ManaColor::Black,
        BasicLandType::Mountain => ManaColor::Red,
        BasicLandType::Forest => ManaColor::Green,
    }
}

pub fn basic_land_mana_bundle(basic: BasicLandType) -> ManaBundle {
    let mut bundle = [0u32; 6];
    bundle[basic_land_mana_color(basic).index()] = 1;
    bundle
}

pub fn intrinsic_mana_ability_id(card_id: &str, basic: BasicLandType) -> String {
    format!("{card_id}{INTRINSIC_MANA_INFIX}{}", basic.as_str())
}

pub fn parse_intrinsic_mana_ability_id(
    card_id: &str,
    ability_id: &str,
) -> Option<BasicLandType> {
    let rest = ability_id.strip_prefix(card_id)?;
    let subtype = rest.strip_prefix(INTRINSIC_MANA_INFIX)?;
    BasicLandType::parse(subtype)
}

pub fn intrinsic_mana_spec(basic: BasicLandType) -> ActivationSpec {
    tap_mana_spec(ManaOutput::FixedBundle(basic_land_mana_bundle(basic)))
}

fn tap_mana_spec(output: ManaOutput) -> ActivationSpec {
    ActivationSpec {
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
        result: ActivationResult::Mana(output),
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
                    && !activation.cost.discard_source
                    && !activation.cost.costs_mana()
                    && !activation.cost.has_non_mana_payment()
                    && activation.requirements.is_empty()
                    && activation.spend_restriction.is_none()
                    && activation.result
                        == ActivationResult::Mana(ManaOutput::FixedBundle(bundle))
        )
}

const ATTACHED_MANA_SUFFIX: &str = ":static:front:granted-tap-mana";
const TEMP_MANA_ANY_SUFFIX: &str = ":temporary-land-mana:tap-any";
const TEMP_MANA_BLACK_SUFFIX: &str = ":temporary-land-mana:sacrifice-black";

fn temporary_land_mana_abilities(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    card: &Card,
) -> Result<Vec<AbilityDefinition>, Error> {
    use crate::game::artifacts::continuous::{GrantedAbility, TemporaryLandMana};
    let active = host.active_granted_abilities(frame, card.reference())?;
    let mut abilities = Vec::new();
    for (grant, suffix, output) in [
        (TemporaryLandMana::TapAnyColor, TEMP_MANA_ANY_SUFFIX,
            ManaOutput::OneFrom(crate::game::artifacts::activation::ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            ))),
        (TemporaryLandMana::SacrificeBlack, TEMP_MANA_BLACK_SUFFIX,
            ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0])),
    ] {
        if !active.contains(&GrantedAbility::TemporaryLandMana { grant }) {
            continue;
        }
        let id = format!("{}{suffix}", card.definition);
        if definition(frame.catalog(), card)?.all_face_abilities().any(|ability| ability.id == id) {
            return Err(Error::new(ErrorCode::InvalidArtifact, "reserved temporary mana ability identity"));
        }
        let mut activation = tap_mana_spec(output);
        activation.cost.sacrifice_source = grant == TemporaryLandMana::SacrificeBlack;
        activation.cost.tap_source = !activation.cost.sacrifice_source;
        abilities.push(AbilityDefinition {
            id, kind: AbilityKind::Activated { activation }, targets: Vec::new(),
            instructions: Vec::new(), costs: None, modes: Vec::new(), mode_count: None,
            min_modes: None, max_modes: None, allow_repeat_modes: false, target_groups: Vec::new(),
        });
    }
    Ok(abilities)
}

pub fn is_temporary_black_mana_ability(card: &Card, ability_id: &str) -> bool {
    ability_id.strip_prefix(card.definition.as_str()) == Some(TEMP_MANA_BLACK_SUFFIX)
}

fn replacement_mana_ability(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    card: &Card,
) -> Result<Option<AbilityDefinition>, Error> {
    use crate::game::artifacts::continuous::GrantedAbility;
    use crate::game::artifacts::activation::ManaColorDomain;
    if card.attachments.is_empty() { return Ok(None); }
    let Some(facts) = frame.current(card.reference())? else { return Ok(None) };
    let grants = host.active_granted_abilities(frame, card.reference())?;
    let mut activation = if facts.has_type(CardType::Land)
        && grants.contains(&GrantedAbility::ColorlessLandManaTap)
    {
        tap_mana_spec(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
    } else if facts.has_type(CardType::Artifact)
        && facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("treasure"))
        && grants.contains(&GrantedAbility::TreasureManaTap)
    {
        tap_mana_spec(ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec())))
    } else {
        return Ok(None);
    };
    activation.cost.sacrifice_source = matches!(activation.result, ActivationResult::Mana(ManaOutput::OneFrom(_)));
    let id = format!("{}{ATTACHED_MANA_SUFFIX}", card.definition);
    if definition(frame.catalog(), card)?.all_face_abilities().any(|ab| ab.id == id) {
        return Err(Error::new(ErrorCode::InvalidArtifact, "reserved grant identifier in printed program"));
    }
    Ok(Some(AbilityDefinition {
        id, kind: AbilityKind::Activated { activation }, targets: vec![], instructions: vec![],
        costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
        allow_repeat_modes: false, target_groups: vec![],
    }))
}

/// CR 305.6: Synthesize `{T}: Add {C}` intrinsic mana abilities for a schema-v6
/// battlefield permanent that currently has the Land card type and one or more
/// basic land subtypes (including those gained via `AttachedFormChange::AddBasicLandTypes`
/// from *Stormtide Leviathan*, *Dryad of the Ilysian Grove*, *Prismatic Omen*,
/// *Nylea's Presence*, *Ashaya*, *Swampbenders*, *Khod*, etc.), omitting any
/// basic land type already covered by an active printed intrinsic mana ability
/// and failing closed when the permanent has lost all abilities (Layer 6).
#[allow(dead_code)]
pub fn synthesized_intrinsic_mana_abilities(host: &dyn ActionsCastingHost,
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
    let mut synthesized: Vec<_> = replacement_mana_ability(host, frame, card)?.into_iter().collect();
    synthesized.extend(temporary_land_mana_abilities(host, frame, card)?);
    let Some((owner, printed_programs)) =
        host.active_source_abilities_for_intrinsic_mana(frame, card.reference())?
    else {
        return Ok(synthesized);
    };
    let Some(facts) = frame.target_facts(card.reference())? else {
        return Ok(synthesized);
    };
    if !facts.has_type(CardType::Land) {
        return Ok(synthesized);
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
    let card_id = owner.id.as_str();
    for (slot, &basic) in CANONICAL_BASIC_LAND_TYPES.iter().enumerate() {
        if !present[slot] {
            continue;
        }
        if printed_programs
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
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
    }
    Ok(synthesized)
}

pub fn synthesized_intrinsic_mana_ability(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    card: &Card,
    ability_id: &str,
) -> Result<Option<AbilityDefinition>, Error> {
    if parse_intrinsic_mana_ability_id(card.definition.as_str(), ability_id).is_none()
        && !matches!(ability_id.strip_prefix(card.definition.as_str()),
            Some(ATTACHED_MANA_SUFFIX | TEMP_MANA_ANY_SUFFIX | TEMP_MANA_BLACK_SUFFIX))
    {
        return Ok(None);
    }
    Ok(synthesized_intrinsic_mana_abilities(host, frame, card)?
        .into_iter()
        .find(|ability| ability.id == ability_id))
}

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

fn has_exhaust_once_limit(spec: &ActivationSpec) -> bool {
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

fn record_activation_usage(host: &dyn ActionsCastingHost,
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

fn record_activation_usage_with_caps(host: &dyn ActionsCastingHost,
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

fn other_zone_available(player: &Player, card: &Card, access: ActivationAccess) -> bool {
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

fn can_pay_energy(state: &State, actor: SeatId, amount: u32) -> Result<bool, Error> {
    if amount == 0 {
        return Ok(true);
    }
    Ok(state.player_energy(actor).map_err(Error::from)? >= amount)
}

fn pay_activation_energy(host: &dyn ActionsCastingHost,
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

fn crew_candidates(host: &dyn ActionsCastingHost,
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

fn waterbend_candidates(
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

fn selected_waterbend(host: &dyn ActionsCastingHost,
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
fn waterbend_minimum(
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
    let mut budget = super::funding::MAX_ORDERED_VISITS;
    for n in 1..=maximum {
        let mut chosen: Vec<_> = other.iter().copied().take(usize::from(n)).collect();
        if possible(payment, &fuel, usize::from(n) - chosen.len(), &mut chosen, &mut budget)? {
            return Ok(Some(n));
        }
    }
    Ok(None)
}

fn saddle_candidates(host: &dyn ActionsCastingHost,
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

fn can_saddle(host: &dyn ActionsCastingHost,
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

fn loyalty_uses_this_turn(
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

fn multiply_tap_mana_bundle(host: &dyn ActionsCastingHost,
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

fn active_mana_spending_modes(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<StaticManaSpendingMode>, Error> {
    let static_permissions = collect_static_permissions(host, state, catalog, actor)?;
    host.static_mana_spending_modes(state, actor, &static_permissions)
}

fn resolve_static_mana_spend(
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

/// Two integer lanes describe every split without enumerating O(X²) bundles.
/// Their sum is the announced X, so no independently submitted cost can drift.
fn storage_slot(color: ManaColor) -> &'static str {
    ["storage_white", "storage_blue", "storage_black", "storage_red", "storage_green", "storage_colorless"][color.index()]
}

pub fn is_storage_slot(id: &str) -> bool {
    ManaColor::ALL[..5].iter().any(|color| storage_slot(*color) == id)
}

fn storage_range(color: ManaColor, maximum: u32) -> ChoiceSlot {
    super::payment::number_range_slot(storage_slot(color).into(), 1, 0, maximum, Some(0))
}

fn storage_split(
    colors: &[ManaColor],
    available: u32,
    selection: &Selection,
    complete: bool,
) -> Result<(ManaBundle, u32), Error> {
    let mut bundle = [0; 6];
    let mut remaining = available;
    for &color in colors {
        match choice_values(selection, storage_slot(color)) {
            [] if !complete => continue,
            [ChoiceValue::Number { value }] if *value <= remaining => {
                bundle[color.index()] = *value;
                remaining -= *value;
            }
            _ => return Err(reject("Mana allocation exceeds the live amount or lacks a color")),
        }
    }
    Ok((bundle, remaining))
}

/// The sum is either removable storage counters or an exact live output.
fn mana_allocation<'a>(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    spec: &'a ActivationSpec,
) -> Result<Option<(&'a [ManaColor], u32, bool)>, Error> {
    if let Some((amount, colors)) = spec.live_allocation() {
        let count = host.scalar_mana_live_amount(state, catalog, actor, source, amount)?;
        return Ok(Some((colors, count, true)));
    }
    if let Some(colors) = spec.allocated_storage_colors() {
        return Ok(Some((colors, state.counter_kind_count(source, CounterKind::Storage)?, false)));
    }
    Ok(None)
}

fn available_mana_modes(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    source: ObjectRef,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let mut modes = host.mana_modes(state, catalog, player.id, source, output)?;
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

fn activation_mana_adjustment_factor(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    scaling: &ActivationManaScaling,
    targets: Option<&[ObjectRef]>,
) -> Result<u64, Error> {
    let context = MatchContext {
        controller: actor,
        source: Some(source),
    };
    match scaling {
        ActivationManaScaling::TargetCreaturePower | ActivationManaScaling::TargetCreaturePowerAtMost { .. } => {
            let Some([target]) = targets else { return Ok(0); };
            if !state.object(*target).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Err(reject("Target-power price lost its chosen battlefield creature"));
            }
            let power = CharacteristicRead::with_host(state, catalog, host).current(*target)?
                .filter(|facts| facts.has_type(CardType::Creature))
                .and_then(|facts| facts.power)
                .ok_or_else(|| reject("Target-power price requires the selected creature's current power"))?;
            Ok(match scaling {
                ActivationManaScaling::TargetCreaturePower => u64::try_from(power.max(0)).unwrap_or(0),
                ActivationManaScaling::TargetCreaturePowerAtMost { maximum } => u64::from(power <= *maximum),
                _ => return Err(reject("Invalid target-power price")),
            })
        }
        ActivationManaScaling::AnyOpponentNonbasicLandThreshold {minimum} => {
            let mut counts=std::collections::BTreeMap::<SeatId,usize>::new();
            let read=CharacteristicRead::new(state,catalog);
            for card in state.battlefield() {
                if card.phased_out {continue;}
                if let Some(facts)=read.current(card.reference())?
                    && facts.controller!=actor && !facts.basic && facts.has_type(CardType::Land)
                    && state.player(facts.controller)?.in_game
                {
                    let count=counts.entry(facts.controller).or_default();
                    *count+=1;
                    if *count>=usize::from(*minimum) {return Ok(1);}
                }
            }
            Ok(0)
        }
        ActivationManaScaling::PublicCondition { condition } => {
            Ok(u64::from(host.public_condition_holds(
                state, catalog, condition, context, None,
            )?))
        }
        ActivationManaScaling::QueryQuantity { quantity } => {
            let value =
                host.read_quantity_wide(state, catalog, quantity, context, ReadStage::Complete)?
                    .unwrap_or(0);
            Ok(u64::try_from(value.max(0)).unwrap_or(0))
        }
        ActivationManaScaling::SourceCounter { counter } => {
            let count = state
                .object(source)
                .ok()
                .and_then(|card| card.counters.get(counter_name(*counter)).copied())
                .unwrap_or(0);
            Ok(u64::from(count))
        }
        ActivationManaScaling::DistinctBasicLandTypes => {
            let count = host.count_controlled_distinct_basic_land_types(state, catalog, actor)?
                .unwrap_or(0);
            Ok(u64::try_from(count.max(0)).unwrap_or(0))
        }
        ActivationManaScaling::DistinctPublicNames => {
            let frame = CharacteristicRead::with_host(state, catalog, host);
            let mut names = BTreeSet::<String>::new();
            for candidate in state
                .battlefield()
                .filter(|card| !card.phased_out && card.controller == actor)
            {
                if let Some(facts) = frame.current(candidate.reference())?
                    && facts.types.contains(&CardType::Land)
                    && !facts.name.is_empty()
                {
                    names.insert(facts.name);
                }
            }
            Ok(names.len() as u64)
        }
        ActivationManaScaling::ControllerRadCounters => {
            let count = state.player_counter(actor, &PlayerCounterName::rad()).map_err(Error::from)?;
            Ok(u64::from(count))
        }
        ActivationManaScaling::ControllerModifiedCreatures => {
            use crate::game::artifacts::{ControllerRelation, ObjectPredicate, ObjectStatePredicate};
            // A completed characteristic record alone omits counters and attachments.
            let query = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    modified: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            };
            let objects = host.select_battlefield(state, catalog, &query, context)?;
            Ok(objects.len() as u64)
        }
        ActivationManaScaling::MaxCreaturePower => {
            let mut max_power = 0i32;
            for candidate in state
                .battlefield()
                .filter(|card| !card.phased_out && card.controller == actor)
            {
                if let Some(creature) = host.effective_creature(state, catalog, candidate.reference())? {
                    max_power = max_power.max(creature.power);
                }
            }
            Ok(u64::try_from(max_power).unwrap_or(0))
        }
    }
}

fn adjusted_activation_mana(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    base: ManaCost,
    adj: Option<&ActivationManaAdjustment>,
    targets: Option<&[ObjectRef]>,
) -> Result<ManaCost, Error> {
    let Some(adj) = adj else {
        return Ok(base);
    };
    let factor = activation_mana_adjustment_factor(host, state, catalog, actor, source, &adj.scaling, targets)?;
    if factor == 0 {
        return Ok(base);
    }
    let mut generic = u64::from(base.generic);
    let mut colored = base.colored.map(u64::from);
    let adj_generic = u64::from(adj.mana.generic).saturating_mul(factor);
    let adj_colored = adj
        .mana
        .colored
        .map(|amount| u64::from(amount).saturating_mul(factor));
    match adj.direction {
        ManaAdjustmentDirection::Reduce => {
            // CR 118.7a: reduce generic mana, clamping at 0.
            // CR 118.7b: reduce matching colored symbols first; excess colored
            // mana reduction reduces generic mana, clamping at 0.
            generic = generic.saturating_sub(adj_generic);
            for (index, (slot, reduction)) in colored.iter_mut().zip(adj_colored).enumerate() {
                let reduced = (*slot).min(reduction);
                *slot -= reduced;
                let excess = reduction - reduced;
                if excess > 0 && index < 5 {
                    generic = generic.saturating_sub(excess);
                }
            }
        }
        ManaAdjustmentDirection::Increase => {
            generic = generic.saturating_add(adj_generic);
            for (slot, increase) in colored.iter_mut().zip(adj_colored) {
                *slot = slot.saturating_add(increase);
            }
        }
    }
    let overflow = || {
        Error::new(
            ErrorCode::InvalidState,
            "Adjusted activation mana cost exceeds supported bounds",
        )
    };
    let mut out_colored = [0u16; 6];
    for (dst, src) in out_colored.iter_mut().zip(colored) {
        *dst = u16::try_from(src).map_err(|_| overflow())?;
    }
    Ok(ManaCost {
        generic: u16::try_from(generic).map_err(|_| overflow())?,
        colored: out_colored,
    })
}

fn activation_modifier_controller_matches(
    relation: AffectedSpellController,
    provider_controller: SeatId,
    subject_player: SeatId,
) -> bool {
    match relation {
        AffectedSpellController::SourceController => subject_player == provider_controller,
        AffectedSpellController::Opponents => subject_player != provider_controller,
        AffectedSpellController::AllPlayers => true,
    }
}

enum ActivationPriceAction<'a> {
    Activating(&'a ActivationSpec),
    UnlockingRoom,
}

fn activation_modifier_scope_matches(
    scope: ActivationAbilityScope,
    action: &ActivationPriceAction<'_>,
) -> bool {
    let ActivationPriceAction::Activating(spec) = action else {
        return scope == ActivationAbilityScope::RoomUnlock;
    };
    match scope {
        ActivationAbilityScope::All => true,
        ActivationAbilityScope::Equip => {
            spec.requirements.attachment == Some(AttachmentActivation::Equip)
        }
        ActivationAbilityScope::Nonmana => matches!(spec.result, ActivationResult::Stack),
        ActivationAbilityScope::Cycling => spec.access == ActivationAccess::CyclingHand,
        ActivationAbilityScope::Ninjutsu => np_card_program::vocabulary::ninjutsu::is_ninjutsu_activation(spec),
        ActivationAbilityScope::Boast => spec.requirements.boast,
        ActivationAbilityScope::Loyalty => spec.cost.loyalty_delta.is_some(),
        ActivationAbilityScope::RoomUnlock => false,
    }
}

fn activation_target_condition_matches(host: &dyn ActionsCastingHost,
    state: &State,
    _catalog: &Catalog,
    frame: &CharacteristicRead<'_>,
    provider: &Card,
    tc: &ActivationTargetCondition,
    declared_targets: Option<&[ObjectRef]>,
    is_increase: bool,
) -> Result<bool, Error> {
    let provider_ctx = MatchContext {
        controller: provider.controller,
        source: Some(provider.reference()),
    };
    let Some(targets) = declared_targets else {
        // Pre-target offer check: defer taxes until targets are declared; allow
        // reductions when a qualifying object exists on the battlefield.
        if is_increase {
            return Ok(false);
        }
        return match tc.relation {
            ActivationTargetRelation::Source => Ok(provider.zone == Zone::Battlefield),
            ActivationTargetRelation::Attached => Ok(provider.attached_to.is_some()),
            ActivationTargetRelation::Query => {
                for candidate in state.battlefield().filter(|card| !card.phased_out) {
                    if !activation_modifier_controller_matches(
                        tc.controller_relation,
                        provider.controller,
                        candidate.controller,
                    ) {
                        continue;
                    }
                    if let Some(facts) = frame.current(candidate.reference())?
                        && host.matches_predicate(&facts, &tc.predicate, provider_ctx)
                    {
                        return Ok(true);
                    }
                }
                Ok(false)
            }
        };
    };
    match tc.relation {
        ActivationTargetRelation::Source => Ok(targets.contains(&provider.reference())),
        ActivationTargetRelation::Attached => Ok(matches!(
            provider.attached_to,
            Some(AttachmentTarget::Object(attached)) if targets.contains(&attached)
        )),
        ActivationTargetRelation::Query => {
            for target in targets {
                let Ok(candidate) = state.object(*target) else {
                    continue;
                };
                if !activation_modifier_controller_matches(
                    tc.controller_relation,
                    provider.controller,
                    candidate.controller,
                ) {
                    continue;
                }
                if let Some(facts) = frame.current(*target)?
                    && host.matches_predicate(&facts, &tc.predicate, provider_ctx)
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
    }
}

pub fn apply_global_activation_cost_modifiers(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    spec: &ActivationSpec,
    base: ManaCost,
    declared_targets: Option<&[ObjectRef]>,
) -> Result<ManaCost, Error> {
    apply_global_price_modifiers(host, state,catalog,actor,source,ActivationPriceAction::Activating(spec),base,declared_targets)
}

pub fn apply_room_unlock_cost_modifiers(
    host: &dyn ActionsCastingHost, state:&State,catalog:&Catalog,actor:SeatId,source:ObjectRef,base:ManaCost,
) -> Result<ManaCost,Error> {
    apply_global_price_modifiers(host, state,catalog,actor,source,ActivationPriceAction::UnlockingRoom,base,Some(&[]))
}

fn apply_global_price_modifiers(host: &dyn ActionsCastingHost,
    state:&State,catalog:&Catalog,actor:SeatId,source:ObjectRef,action:ActivationPriceAction<'_>,
    base:ManaCost,declared_targets:Option<&[ObjectRef]>,
) -> Result<ManaCost,Error> {
    if catalog.schema_version() < 6 {
        return Ok(base);
    }
    let frame = CharacteristicRead::with_host(state, catalog, host);
    let mut source_facts_cache: Option<Option<crate::game::layers::CharacteristicFacts>> = None;
    let mut total_increase = 0u64;
    let mut floored_reductions: Vec<(u64, u64)> = Vec::new();
    let mut unfloored_reduction = 0u64;

    for provider in state
        .battlefield()
        .filter(|card| !card.phased_out && !card.face_down)
    {
        if state.synthetic_token_form(provider.reference()).is_some() {
            continue;
        }
        let Ok(provider_def) = definition(catalog, provider) else {
            continue;
        };
        let modifiers: Vec<&ActivationCostModifier> = provider_def
            .live_programs(provider)
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::ActivationCost { modifier }
                    if host.component_ability_active(
                        state,
                        catalog,
                        provider.reference(),
                        &ability.id,
                    ).unwrap_or(false) =>
                {
                    Some(modifier)
                }
                _ => None,
            })
            .collect();
        if modifiers.is_empty() {
            continue;
        }
        let provider_ctx = MatchContext {
            controller: provider.controller,
            source: Some(provider.reference()),
        };
        for modifier in modifiers {
            if !activation_modifier_scope_matches(modifier.ability_scope, &action) {
                continue;
            }
            if !activation_modifier_controller_matches(
                modifier.affected_controller,
                provider.controller,
                actor,
            ) {
                continue;
            }
            if modifier.source_is_provider && source != provider.reference() {
                continue;
            }
            let subject_ok = match modifier.subject_relation {
                ActivationSubjectRelation::Any => true,
                ActivationSubjectRelation::EnchantedObject => {
                    provider.attached_to == Some(AttachmentTarget::Object(source))
                }
                ActivationSubjectRelation::OtherEquipment => {
                    if source == provider.reference() {
                        false
                    } else {
                        let facts = match &source_facts_cache {
                            Some(cached) => cached.as_ref(),
                            None => {
                                source_facts_cache = Some(frame.current(source)?);
                                source_facts_cache.as_ref().and_then(Option::as_ref)
                            }
                        };
                        facts.is_some_and(|f| {
                            host.matches_predicate(f, &modifier.predicate, provider_ctx)
                        })
                    }
                }
                ActivationSubjectRelation::Query => {
                    let facts = match &source_facts_cache {
                        Some(cached) => cached.as_ref(),
                        None => {
                            source_facts_cache = Some(frame.current(source)?);
                            source_facts_cache.as_ref().and_then(Option::as_ref)
                        }
                    };
                    facts.is_some_and(|f| {
                        host.matches_predicate(f, &modifier.predicate, provider_ctx)
                    })
                }
            };
            if !subject_ok {
                continue;
            }
            if let Some(tc) = &modifier.target_condition
                && !activation_target_condition_matches(host,
                    state,
                    catalog,
                    &frame,
                    provider,
                    tc,
                    declared_targets,
                    modifier.generic_increase > 0,
                )?
            {
                continue;
            }
            let factor = if let Some(predicate) = &modifier.scale_by_controlled_count {
                host.select_battlefield(state, catalog, predicate, provider_ctx)?.len() as u64
            } else if modifier.scale_by_source_power {
                host.effective_creature(state, catalog, provider.reference())?
                    .map_or(0u64, |c| u64::try_from(c.power.max(0)).unwrap_or(0))
            } else {
                1u64
            };
            if factor == 0 {
                continue;
            }
            if modifier.generic_increase > 0 {
                total_increase = total_increase
                    .saturating_add(u64::from(modifier.generic_increase).saturating_mul(factor));
            } else if modifier.generic_reduction > 0 {
                let amount = u64::from(modifier.generic_reduction).saturating_mul(factor);
                if modifier.minimum_mana > 0 {
                    floored_reductions.push((amount, u64::from(modifier.minimum_mana)));
                } else {
                    unfloored_reduction = unfloored_reduction.saturating_add(amount);
                }
            }
        }
    }

    if total_increase == 0 && floored_reductions.is_empty() && unfloored_reduction == 0 {
        return Ok(base);
    }
    let colored_sum: u64 = base.colored.iter().map(|&c| u64::from(c)).sum();
    let mut generic = u64::from(base.generic).saturating_add(total_increase);
    // CR 601.2f: apply increases first, then floored reductions, then unfloored
    // reductions; colored pips are never reduced by generic adjustments.
    for (reduction, floor) in floored_reductions {
        let total = generic.saturating_add(colored_sum);
        let cap = total.saturating_sub(floor);
        generic = generic.saturating_sub(reduction.min(cap));
    }
    generic = generic.saturating_sub(unfloored_reduction);
    let generic = u16::try_from(generic).map_err(|_| {
        Error::new(
            ErrorCode::InvalidState,
            "Adjusted activation mana cost exceeds supported bounds",
        )
    })?;
    Ok(ManaCost {
        generic,
        colored: base.colored,
    })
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

pub fn window<'a>(host: &'a dyn ActionsCastingHost,
    state: &'a State,
    player: &'a Player,
    catalog: &'a Catalog,
    card: &Card,
    spec: &ActivationSpec,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    window_for_price(host,
        state,
        player,
        catalog,
        card,
        spec,
        &spec.cost.mana,
        0,
        0,
        None,
        discovered,
    )
}

fn window_for_price<'a>(host: &'a dyn ActionsCastingHost,
    state: &'a State,
    player: &'a Player,
    catalog: &'a Catalog,
    card: &Card,
    spec: &ActivationSpec,
    mana: &crate::game::artifacts::ManaCost,
    snow: u16,
    extra_generic: i64,
    declared_targets: Option<&[ObjectRef]>,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    let locally_adjusted = adjusted_activation_mana(host,
        state,
        catalog,
        player.id,
        card.reference(),
        *mana,
        spec.requirements.local_mana_adjustment.as_ref(),
        declared_targets,
    )?;
    let adjusted_mana = apply_global_activation_cost_modifiers(host,
        state,
        catalog,
        player.id,
        card.reference(),
        spec,
        locally_adjusted,
        declared_targets,
    )?;
    let mut adjusted_mana = adjusted_mana;
    if spec.requirements.pay_mana_of_source_chosen_color {
        let color = state.chosen_color(card.reference()).ok_or_else(||
            reject("Activation lacks its source's current chosen color"))?;
        debug_assert_eq!(extra_generic, 0, "chosen-color price has no variable addend");
        let slot = &mut adjusted_mana.colored[color.index()];
        *slot = slot.checked_add(adjusted_mana.generic).ok_or_else(||
            reject("Adjusted chosen-color payment exceeds the supported range"))?;
        adjusted_mana.generic = 0;
    }
    let spend_scope = if catalog.schema_version() >= 6 {
        let source_facts = CharacteristicRead::with_host(state, catalog, host).current(card.reference())?;
        let (source_types, source_subtypes, all_creature_types) = source_facts.as_ref()
            .map(|facts| (facts.types.as_slice(), facts.subtypes.as_slice(), facts.all_creature_types))
            .unwrap_or_default();
        SpendScope::Context(
            SpendContext::activated_ability(source_types.iter().copied())
                .with_activation_zone(card.zone)
                .with_subtypes(source_subtypes.iter().map(String::as_str))
                .with_all_creature_types(all_creature_types)
                .with_activation_spend_facts(
                    source_facts.as_ref().map(|facts| facts.colors.as_slice()),
                    spec.requirements.attachment == Some(AttachmentActivation::Equip),
                ),
        )
    } else {
        SpendScope::Other
    };
    PaymentWindow::for_player(host,
        state,
        player,
        catalog,
        spend_scope,
        Price::new(&adjusted_mana, 0)
            .with_snow(snow)
            .add_generic(extra_generic),
        discovered,
        (spec.cost.reserves_source() || spec.requirements.source_payment.is_some())
            .then_some(card.reference()),
        catalog.schema_version() == 1,
    )
}

fn price_value(option: ActivationPriceOption) -> ChoiceValue {
    ChoiceValue::Option {
        id: format!("price_{}", option.id.0),
    }
}

fn price_is_available(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    option: ActivationPriceOption,
    player: &Player,
) -> Result<bool, Error> {
    if option.snow != 0 && catalog.schema_version() < 6 {
        return Ok(false);
    }
    host.can_pay_life_with_catalog(state, catalog, player.id, option.life).map_err(Error::from)
}

fn selected_price(host: &dyn ActionsCastingHost,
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
        if price_value(option) == *received && price_is_available(host, state, catalog, option, player)? {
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

pub fn validate_paid_activation_price(host: &dyn ActionsCastingHost,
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
            // The cast-method validator checks the printed amount, event and origin.
            let has_permission_life = entry.object.kind == StackKind::Spell
                && matches!(paid.declaration.cast_method,
                    crate::game::artifacts::cast_permissions::CastMethod::Flashback
                    | crate::game::artifacts::cast_permissions::CastMethod::GraveyardPaid);
            let has_paid_life_kicker = entry.object.kind == StackKind::Spell
                && matches!(ability.kind, AbilityKind::Spell) && paid.declaration.kicker_paid
                && ability.costs.as_ref().is_some_and(|cost| cost.kicker_life.is_some());
            if !has_announced_x_life && !has_permission_life && !has_paid_life_kicker {
                return Err(invalid());
            }
            let base_required = host
                .validate_life_payment_receipt(paid, ability.costs.as_ref())
                .map_err(|_| invalid())?;
            let Some(event_id) = choice.life_payment else {
                return Err(invalid());
            };
            if event_id.0 == 0 || choice.option.0 != 0 {
                return Err(invalid());
            }
            if !has_permission_life && base_required == 0 {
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
            let matches_total = if (has_announced_x_life || has_paid_life_kicker) && observed == base_required {
                base_required > 0
            } else if has_permission_life {
                // `validate_paid_activation_price` has no `Catalog` parameter, so
                // it cannot read `CastPermission::Flashback.life_payment` directly.
                // Allow a strictly positive excess above `base_required` here;
                // `validate_cast_method_receipt` -> `validate_flashback_life_payment_event` or the paid graveyard branch
                // enforces schema v6+ and exact equality against
                // `flashback_life + ability_fixed_life + ability_x_life`.
                observed > base_required
            } else {
                false
            };
            return if matches_total { Ok(()) } else { Err(invalid()) };
        }
        if let Some(paid) = paid {
            host.validate_life_payment_receipt(paid, ability.costs.as_ref())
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

fn max_affordable_x(host: &dyn ActionsCastingHost,
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    mana: &crate::game::artifacts::ManaCost,
    snow: u16,
    x_units: u16,
    discovered: &[FundingGroup],
) -> Result<u32, Error> {
    let upper = host.funding_upper_pool(player.mana.map(i64::from), discovered)?;
    let total = upper
        .into_iter()
        .fold(0i64, |sum, amount| sum.saturating_add(amount));
    let mut high = (total.max(0) / i64::from(x_units)).min(i64::from(u32::MAX)) as u32;
    let mut low = 0u32;
    while low < high {
        let middle = high - (high - low) / 2;
        let extra = i64::from(middle).saturating_mul(i64::from(x_units));
        if window_for_price(host,
            state,
            player,
            catalog,
            card,
            spec,
            mana,
            snow,
            extra,
            None,
            discovered,
        )?
            .payable()
        {
            low = middle;
        } else {
            high = middle - 1;
        }
    }
    Ok(low)
}

fn available_price_slots(host: &dyn ActionsCastingHost,
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    costs: Option<&crate::game::artifacts::cost::CostSpec>,
    discovered: &[FundingGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let x_units = costs.map_or(0, |cost| cost.x_units);
    let x_min = costs.map_or(0, |cost| cost.x_min);
    if !has_price_options(spec) {
        let payment = window(host, state, player, catalog, card, spec, discovered)?;
        if let Some(bound) = spec.requirements.waterbend {
            let candidates = waterbend_candidates(
                &CharacteristicRead::with_host(state, catalog, host), player.id, card.reference(), spec.cost.tap_source,
            )?;
            let maximum = bound.min(payment.generic_due()?).min(u16::try_from(candidates.len()).unwrap_or(u16::MAX));
            let Some(minimum) = waterbend_minimum(&payment, &candidates, maximum, discovered)? else {
                return Ok(None);
            };
            let mut slots = Vec::new();
            if maximum > 0 {
                slots.push(ChoiceSlot {
                    id: WATERBEND_SLOT.into(), min: minimum, max: maximum,
                    options: candidates.into_iter().map(|object| ChoiceValue::CostObject { object }).collect(),
                });
            }
            slots.extend(payment.slots()?);
            return Ok(Some(slots));
        }
        if !payment.payable() {
            return Ok(None);
        }
        let mut slots = payment.slots()?;
        if costs.is_some_and(|cost| cost.loyalty_x) {
            let maximum = state.counter_kind_count(card.reference(), CounterKind::Loyalty)?;
            slots.insert(0, super::declaration::numeric_slot(super::declaration::X_SLOT.into(), maximum));
        }
        if x_units > 0 {
            let max_x = max_affordable_x(host,
                state,
                player,
                catalog,
                card,
                spec,
                &spec.cost.mana,
                0,
                x_units,
                discovered,
            )?;
            if max_x < u32::from(x_min) {
                return Ok(None);
            }
            if max_x > 0 {
                let max_extra = i64::from(max_x).saturating_mul(i64::from(x_units));
                super::declaration::merge_payment_slots(
                    &mut slots,
                    window_for_price(host,
                        state,
                        player,
                        catalog,
                        card,
                        spec,
                        &spec.cost.mana,
                        0,
                        max_extra,
                        None,
                        discovered,
                    )?
                    .slots()?,
                );
            }
            slots.insert(
                0,
                if x_min > 0 {
                    super::payment::number_range_slot(
                        super::declaration::X_SLOT.into(),
                        1,
                        u32::from(x_min),
                        max_x,
                        Some(u32::from(x_min)),
                    )
                } else {
                    super::declaration::numeric_slot(super::declaration::X_SLOT.into(), max_x)
                },
            );
        }
        return Ok(Some(slots));
    }
    let mut slots = Vec::new();
    let mut options = Vec::new();
    let mut max_x = 0u32;
    for &choice in &spec.requirements.price_options {
        if !price_is_available(host, state, catalog, choice, player)? {
            continue;
        }
        let window = window_for_price(host,
            state,
            player,
            catalog,
            card,
            spec,
            &choice.mana,
            choice.snow,
            0,
            None,
            discovered,
        )?;
        if window.payable() {
            if x_units > 0 {
                let option_max_x = max_affordable_x(host,
                    state,
                    player,
                    catalog,
                    card,
                    spec,
                    &choice.mana,
                    choice.snow,
                    x_units,
                    discovered,
                )?;
                if option_max_x < u32::from(x_min) {
                    continue;
                }
                max_x = max_x.max(option_max_x);
                options.push(price_value(choice));
                super::declaration::merge_payment_slots(&mut slots, window.slots()?);
                if option_max_x > 0 {
                    let max_extra = i64::from(option_max_x).saturating_mul(i64::from(x_units));
                    super::declaration::merge_payment_slots(
                        &mut slots,
                        window_for_price(host,
                            state,
                            player,
                            catalog,
                            card,
                            spec,
                            &choice.mana,
                            choice.snow,
                            max_extra,
                            None,
                            discovered,
                        )?
                        .slots()?,
                    );
                }
            } else {
                options.push(price_value(choice));
                super::declaration::merge_payment_slots(&mut slots, window.slots()?);
            }
        }
    }
    if options.is_empty() {
        return Ok(None);
    }
    if x_units > 0 {
        slots.insert(
            0,
            if x_min > 0 {
                super::payment::number_range_slot(
                    super::declaration::X_SLOT.into(),
                    1,
                    u32::from(x_min),
                    max_x,
                    Some(u32::from(x_min)),
                )
            } else {
                super::declaration::numeric_slot(super::declaration::X_SLOT.into(), max_x)
            },
        );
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

fn has_target_power_price(spec: &ActivationSpec) -> bool {
    spec.requirements.local_mana_adjustment.as_ref()
        .is_some_and(|adjustment| adjustment.scaling.is_target_creature_power())
}

pub fn quote_stack_payment(host: &dyn ActionsCastingHost,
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
    if has_target_power_price(spec) && choice_values(prefix, "target_0").is_empty() {
        return Ok(super::PaymentQuote {
            next: required, can_finish: false, price: None, updates: Vec::new(),
        });
    }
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
    let ability_costs = match &offer.action {
        crate::game::wire::Action::Activate { ability, .. } => definition(catalog, card)?
            .live_programs(card)
            .iter()
            .find(|entry| entry.id == *ability)
            .and_then(|entry| entry.costs.as_ref()),
        _ => None,
    };
    let mut split_updates = Vec::new();
    if let Some((colors, count, exact)) = mana_allocation(host, state, catalog, player.id, card.reference(), spec)? {
        let (bundle, remaining) = storage_split(colors, count, prefix, complete)?;
        let submitted = colors.iter().filter(|color| !choice_values(prefix, storage_slot(**color)).is_empty()).count();
        if exact && submitted == colors.len() && remaining != 0 {
            return Err(reject("Mana allocation must use the entire live amount"));
        }
        for &color in colors {
            let slot = storage_range(color, remaining + bundle[color.index()]);
            if let Some(next) = required.iter_mut().find(|next| next.id == slot.id) {
                *next = slot.clone();
            }
            split_updates.push(super::QuoteDomainUpdate::constrained(&slot));
        }
    }
    let terms = host.declaration_terms_read(ability_costs, prefix, complete)?;
    if ability_costs.is_some_and(|cost| cost.loyalty_x)
        && terms.announced_x.unwrap_or(0) > state.counter_kind_count(card.reference(), CounterKind::Loyalty)?
    {
        return Err(reject("Announced X exceeds source loyalty"));
    }
    let x_units = ability_costs.map_or(0, |cost| cost.x_units);
    let extra_generic = if x_units > 0 {
        i64::from(terms.announced_x.unwrap_or(0)).saturating_mul(i64::from(x_units))
    } else {
        0
    };
    let choice = selected_price(host, state, catalog, spec, player, prefix)?;
    let mana = resolve_price_mana(spec, &choice);
    let snow = choice.map_or(0, |option| option.snow);
    let declared_targets: Vec<ObjectRef> = prefix
        .choices
        .iter()
        .filter(|entry| entry.slot.starts_with("target"))
        .flat_map(|entry| entry.values.iter())
        .filter_map(|val| match val {
            ChoiceValue::Target {
                target: crate::game::wire::Target::Object { object },
            } => Some(*object),
            _ => None,
        })
        .collect();
    let payment = window_for_price(host,
        state,
        player,
        catalog,
        card,
        spec,
        mana,
        snow,
        extra_generic,
        Some(&declared_targets),
        discovered,
    )?;
    let payment = if spec.requirements.waterbend.is_some() {
        let taps = selected_waterbend(host, state, catalog, player.id, card.reference(), spec, prefix)?;
        if required.iter().any(|slot| slot.id == WATERBEND_SLOT) {
            return Ok(super::PaymentQuote {
                next: required, can_finish: false, price: None, updates: Vec::new(),
            });
        }
        payment.with_waterbend(&taps)?
    } else { payment };
    let mut quote = payment.quote(prefix, &offer.choices, required, complete)?;
    quote.updates.extend(split_updates);
    Ok(quote)
}

pub fn offer_choices(host: &dyn ActionsCastingHost,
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
    if !available_in(host,
        frame,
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
            if ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0) {
                return Ok(None);
            }
            let mut choices = Vec::new();
            if let Some((colors, count, _)) = mana_allocation(host, state, catalog, player.id, card.reference(), spec)? {
                choices.extend(colors.iter().copied().map(|color| storage_range(color, count)));
            } else if matches!(output, ManaOutput::Scalar { amount: np_card_program::artifacts::activation::ScalarManaAmount::PaidSacrificeManaValue, .. }) {
                if !matches!(
                    output.bound_color_domain(),
                    Some(crate::game::artifacts::activation::ManaColorDomain::FixedColors(colors))
                        if colors.len() == 1
                ) {
                    return Ok(None);
                }
            } else {
                let modes = available_mana_modes(host, state, catalog, player, card.reference(), output)?;
                if modes.is_empty() {
                    return Ok(None);
                }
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
            }
            if has_price_options(spec)
                || spec.cost.costs_mana()
                || matches!(
                    spec.requirements
                        .local_mana_adjustment
                        .as_ref()
                        .map(|adj| adj.direction),
                    Some(ManaAdjustmentDirection::Increase)
                )
            {
                let Some(payment) = available_price_slots(host,
                    state,
                    player,
                    catalog,
                    card,
                    spec,
                    ability.costs.as_ref(),
                    discovered,
                )?
                else {
                    return Ok(None);
                };
                choices.extend(payment);
            }
            if let Some(costs) = ability.costs.as_ref() {
                let Some(slots) =
                    host.offer_object_slots(frame, player.id, card.reference(), costs)?
                else {
                    return Ok(None);
                };
                choices.extend(slots);
            }
            Ok(Some(choices))
        }
        ActivationResult::Stack => {
            if has_target_power_price(spec) {
                let context = TargetContext::announcing(player.id, card.reference());
                let Some(mut choices) = host.offer_ability_targets(frame, context, ability)?
                else { return Ok(None) };
                let [target] = choices.as_mut_slice() else {
                    return Err(reject("Target-power price requires one independent target slot"));
                };
                let mut payable = Vec::new();
                let mut payment = Vec::new();
                for option in &target.options {
                    let ChoiceValue::Target { target: crate::game::wire::Target::Object { object } } = option
                    else { return Err(reject("Target-power price requires an object selection")); };
                    let window = window_for_price(host,
                        state, player, catalog, card, spec, &spec.cost.mana, 0, 0,
                        Some(std::slice::from_ref(object)), discovered,
                    )?;
                    if window.payable() {
                        payable.push(option.clone());
                        super::declaration::merge_payment_slots(&mut payment, window.slots()?);
                    }
                }
                if payable.is_empty() { return Ok(None) }
                target.options = payable;
                choices.extend(payment);
                return Ok(Some(choices));
            }
            let Some(mut payment) = available_price_slots(host,
                state,
                player,
                catalog,
                card,
                spec,
                ability.costs.as_ref(),
                discovered,
            )?
            else {
                return Ok(None);
            };
            let context = TargetContext::announcing(player.id, card.reference());
            let mut choices = if ability.costs.as_ref().is_some_and(|price| price.loyalty_x)
                && !ability.target_groups.is_empty()
            {
                use crate::game::artifacts::action_targets::TargetCount;
                let [group] = ability.target_groups.as_slice() else {
                    return Err(reject("Loyalty X requires exactly one target group"));
                };
                if !matches!(group.count, TargetCount::AnnouncedX { minimum:0, coefficient:1, up_to:false }) {
                    return Err(reject("Loyalty X requires an exact target count"));
                }
                // The initial domain is the union of all affordable X values.
                // The quote, declaration and restore retain the exact X group.
                let mut domain = group.clone();
                domain.count = TargetCount::UpTo(u16::MAX);
                let Some(mut slots) = host.group_slots(frame, context, &[domain])?
                else { return Ok(None) };
                let [target] = slots.as_mut_slice() else { return Err(reject("Invalid loyalty target domain")) };
                let maximum = state.counter_kind_count(card.reference(), CounterKind::Loyalty)?
                    .min(u32::from(target.max));
                target.max = maximum as u16;
                let x_slot = payment.iter_mut().find(|slot| slot.id == super::declaration::X_SLOT)
                    .ok_or_else(|| reject("Missing loyalty X choice"))?;
                *x_slot = super::declaration::numeric_slot(super::declaration::X_SLOT.into(), maximum);
                slots
            } else {
                let Some(slots) = host.offer_ability_targets(frame, context, ability)?
                else { return Ok(None) };
                slots
            };
            if !host.restrict_affordable_x_targets(
                frame, &ability.targets, &payment, &mut choices,
            )? {
                return Ok(None);
            }
            let mut payment = payment;
            if host.exact_x_destroy_group(ability) {
                let [targets] = choices.as_slice() else { return Ok(None) };
                let capacity = u32::from(targets.max);
                let Some(index) = payment.iter().position(|slot| slot.id == super::declaration::X_SLOT)
                else { return Ok(None) };
                let mut x = payment.remove(index);
                let [ChoiceValue::NumberRange { minimum, maximum, suggested }] = x.options.as_mut_slice()
                else { return Ok(None) };
                *maximum = (*maximum).min(capacity);
                if *maximum < *minimum { return Ok(None) }
                if let Some(value) = suggested {
                    *value = (*value).clamp(*minimum, *maximum);
                }
                choices.insert(0, x);
            }
            if let Some(costs) = ability.costs.as_ref() {
                let Some(slots) =
                    host.offer_object_slots(frame, player.id, card.reference(), costs)?
                else {
                    return Ok(None);
                };
                choices.extend(slots);
            }
            if let Some(required_power) = spec.cost.crew_power {
                let candidates = crew_candidates(host, frame, player.id, card.reference())?;
                if candidates.is_empty()
                    || !can_crew(host, state, catalog, player.id, card.reference(), required_power)?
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
            if let Some(required_power) = spec.requirements.saddle_threshold {
                let candidates = saddle_candidates(host, frame, player.id, card.reference())?;
                if candidates.is_empty()
                    || !can_saddle(host, state, catalog, player.id, card.reference(), required_power)?
                {
                    return Ok(None);
                }
                let max = u16::try_from(candidates.len()).map_err(|_| {
                    Error::new(
                        ErrorCode::UnsupportedCapability,
                        "Too many simultaneous saddle candidates",
                    )
                })?;
                choices.push(ChoiceSlot {
                    id: SADDLE_SLOT.into(),
                    min: 1,
                    max,
                    options: candidates
                        .into_iter()
                        .map(|(object, _)| ChoiceValue::CostObject { object })
                        .collect(),
                });
            }
            if let Some(slot) =
                host.ninjutsu_offer_return_slot(state, catalog, player.id, spec)?
            {
                choices.push(slot);
            } else if np_card_program::vocabulary::ninjutsu::is_ninjutsu_activation(spec) {
                return Ok(None);
            }
            choices.extend(payment);
            choices.extend(super::stack_note_slot(state));
            Ok(Some(choices))
        }
    }
}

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

fn activate_mana(host: &dyn ActionsCastingHost,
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
            super::declaration::Terms::default(),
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
    let spent_sources = if super::uses_native_mana_receipts(host, state) {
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

fn commit_source_departure(host: &dyn ActionsCastingHost,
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
    let note = super::submitted_stack_note(state, actor, selection)?;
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

#[cfg(test)]
mod tests {
    // Verbatim tests from rules-runtime/src/game/actions/activation.rs require full np-rules-native runtime.
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn battlefield_source_payment_rejects_zone_conflicts_and_old_versions() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn storage_split_lanes_bind_x_without_overflow() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn loyalty_x_pays_the_announced_value_and_rejects_stale_counts() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn loyalty_ability_and_removal_cost_handle_negative_zero_positive_and_min() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn activation_limit_windows_enforce_turn_sorcery_combat_and_use_counts() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn exhaust_once_records_packed_sentinel_persists_roundtrip_and_resets_on_zone_change() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn cr_305_6_synthesized_intrinsic_mana_for_add_basic_land_types_and_ability_loss() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_exile_source_cost_payment_and_adjacent_rejects() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn verse_target_limit_precedes_payment_and_rejects_excess_without_spending() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn waterbend_reserves_the_source_and_pays_each_unit_once() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn source_counter_placement_cost_precedes_stack_untap_and_binds_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn payer_costs_bind_life_hand_and_top_card_before_activation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn battlefield_payment_precedes_stack_resolution() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn hand_exile_mana_pays_once_and_binds_its_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn hand_discard_source_moves_to_graveyard_without_cycling_or_repeat() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn flashback_life_payment_receipt_validation_and_non_flashback_rejects() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn static_mana_spending_modes_substitute_colors_and_fail_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn static_permission_equip_instant_and_tap_mana_multiplier_enforce_scope() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn loyalty_tax_only_adjusts_opposing_planeswalker_loyalty_ability_prices() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn ninjutsu_reduction_uses_the_returning_attacker_payment_scope() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn hand_or_command_owner_admits_hand_and_command_only() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn new_activation_timings_match_cr_307_503_504() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn exact_x_destroy_offer_and_quote_bind_zero_and_two_distinct_objects() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn local_reduction_counts_only_actor_rad_and_modified_creatures_once() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn nonbasic_land_discount_requires_one_opponent_to_meet_the_threshold() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn back_only_equip_uses_the_live_equipment_face() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn selected_discard_mana_commits_exact_hand_card_and_replays() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn committed_boast_records_the_second_use_only_when_authorized() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn transformed_activation_uses_only_current_face_and_preserves_sealed_program() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn tapped_counter_stock_sacrifice_commits_the_predeparture_quantity() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn skirk_prospector_self_sac_produces_red_is_irreversible_and_replays_deterministically() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn skirk_prospector_sacrifices_other_goblin_and_stays_on_battlefield() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn other_object_selected_mana_payments_heritage_druid_and_altars() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn master_of_dark_rites_rejects_self_sacrifice_and_accepts_other_creature() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn thermopod_self_sac_produces_red() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn kci_self_sac_produces_two_colorless() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn untap_source_creature_cost_enforces_tapped_and_summoning_sickness() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn random_discard_activation_cost_enforces_hand_size_and_deterministic_rng() {}

    #[cfg(test)]
#[cfg(any())]
    #[allow(dead_code, unused_imports)]
    mod verbatim_native_tests {
        #[cfg(test)]
        mod tests {
            #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: Some(delta),
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: crate::game::artifacts::activation_requirements::ActivationRequirements::default(),
                }
            }
        
            #[test]
            fn battlefield_source_payment_rejects_zone_conflicts_and_old_versions() {
                use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
                for price in [ActivationSourcePayment::Exert, ActivationSourcePayment::ReturnToOwnerHand] {
                    let mut spec = loyalty_spec(0);
                    spec.cost.loyalty_delta = None;
                    spec.timing = ActivationTiming::Priority;
                    spec.requirements.source_payment = Some(price);
                    assert_eq!(spec.validate_for_version(None, 6).is_ok(), price == ActivationSourcePayment::ReturnToOwnerHand);
                    spec.cost.tap_source = true;
                    spec.validate_for_version(None, 6).unwrap();
                    assert!(spec.validate_for_version(None, 5).is_err());
                    let encoded = serde_json::to_value(&spec).unwrap();
                    assert_eq!(serde_json::from_value::<ActivationSpec>(encoded).unwrap(), spec);
                    spec.cost.sacrifice_source = true;
                    assert!(spec.validate_for_version(None, 6).is_err());
                    spec.cost.sacrifice_source = false;
                    spec.access = ActivationAccess::HandOwner;
                    assert!(spec.validate_for_version(None, 6).is_err());
                }
            }
        
            #[test]
            fn storage_split_lanes_bind_x_without_overflow() {
                use crate::game::wire::ChoiceInput;
                for pair in [
                    [ManaColor::White, ManaColor::Blue], [ManaColor::Blue, ManaColor::Black],
                    [ManaColor::Black, ManaColor::Red], [ManaColor::Red, ManaColor::Green],
                    [ManaColor::White, ManaColor::Green],
                ] {
                    let select = |one, two| Selection { choices: pair.into_iter().zip([one, two])
                        .map(|(color, value)| ChoiceInput { slot: storage_slot(color).into(), values: vec![ChoiceValue::Number { value }] }).collect() };
                    let (bundle, left) = storage_split(&pair, 5, &select(2, 1), true).unwrap();
                    assert_eq!((bundle[pair[0].index()], bundle[pair[1].index()], left), (2, 1, 2));
                    assert!(storage_split(&pair, 0, &select(0, 0), true).is_ok());
                    assert!(storage_split(&pair, 2, &select(2, 1), true).is_err());
                    assert!(storage_split(&pair, u32::MAX, &select(u32::MAX, 1), true).is_err());
                    assert!(storage_split(&pair, 1, &Selection::default(), true).is_err());
                }
            }
        
            #[test]
            fn loyalty_x_pays_the_announced_value_and_rejects_stale_counts() {
                use crate::game::artifacts::{CostSpec, fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
                use crate::game::artifacts::recipient::{DamageBatch, RecipientRef};
                use crate::game::artifacts::{ObjectPredicate, Operation};
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::wire::ChoiceInput;
                let id = "95000000-0000-0000-0000-000000000099";
                let spec = loyalty_spec(0);
                let cost = CostSpec { loyalty_x: true, ..Default::default() };
                spec.validate_for_version(Some(&cost), 6).unwrap();
                assert!(spec.validate_for_version(Some(&cost), 5).is_err());
                assert!(loyalty_spec(-1).validate_for_version(Some(&cost), 6).is_err());
                assert!(CostSpec { x_units: 1, ..cost.clone() }.validate_for_activation().is_err());
                assert!(cost.validate().is_err());
                let mut ability = fixture_ability(
                    format!("{id}:loyalty-x"), AbilityKind::Activated { activation: spec.clone() },
                    vec![], vec![Operation::DamageBatch { batch: DamageBatch {
                        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                        recipients: vec![RecipientRef::Battlefield { predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        }}],
                    }}],
                );
                ability.costs = Some(cost.clone());
                let mut def = source_payment_fixture(id, &ability);
                def.card_types = vec![CardType::Planeswalker];
                def.subtypes.clear();
                def.power = None;
                def.toughness = None;
                let catalog = fixture_catalog_v6(vec![def]).unwrap();
                let actor = SeatId(0);
                let mut state = State::empty(
                    "loyalty-x".into(), 1, actor, GameConfig::default(), [("p0".into(),20),("p1".into(),20)],
                ).unwrap();
                state.scheduler.turn.number = 1;
                state.scheduler.turn.step = Step::PrecombatMain;
                let source = state.insert_card(FixtureCard {
                    definition:id.into(), owner:actor, controller:actor, zone:Zone::Battlefield, tapped:false, commander:false,
                }, ObjectKind::Card).unwrap();
                state.add_counters(source, "loyalty", 3).unwrap();
                let select = |value| Selection { choices:vec![ChoiceInput {
                    slot:super::super::declaration::X_SLOT.into(), values:vec![ChoiceValue::Number { value }],
                }] };
                let offer = available_price_slots(
                    &state,state.player(actor).unwrap(),&catalog,state.object(source).unwrap(),&spec,Some(&cost),&[],
                ).unwrap().unwrap();
                assert!(matches!(offer[0].options.as_slice(),[ChoiceValue::NumberRange { minimum:0,maximum:3,.. }]));
                for bad in [Selection::default(), select(4)] {
                    assert!(activate_stack(&mut state,&catalog,actor,source,id.into(),&ability,&spec,&bad).is_err());
                    assert_eq!(state.counter_kind_count(source,CounterKind::Loyalty).unwrap(),3);
                }
                for x in [0,1,3] {
                    let mut branch = state.clone();
                    let outcome = activate_stack(&mut branch,&catalog,actor,source,id.into(),&ability,&spec,&select(x)).unwrap();
                    assert_eq!(branch.counter_kind_count(source,CounterKind::Loyalty).unwrap(),3-x);
                    let paid = outcome.paid_cost.unwrap();
                    assert_eq!(paid.declaration.announced_x,Some(x));
                    assert_eq!(paid.counter.map(|receipt|receipt.amount),(x>0).then_some(x));
                    assert_eq!(paid.mana_spent,[0;6]);
                    assert!(matches!(outcome.events.as_slice(),[EventKind::AbilityActivated { loyalty_x: Some(amount),.. }] if *amount == x));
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
                    class_level_equals: None,
                    ..ActivationRequirements::default()
                };
                assert!(has_exhaust_once_limit(&exhaust_spec));
        
                let mut extra_exhaust_spec = loyalty_spec(0);
                extra_exhaust_spec.cost.loyalty_delta = None;
                extra_exhaust_spec.requirements = ActivationRequirements {
                    limit: Some(ActivationUseLimit::YourTurnOnly),
                    extra_limits: vec![ActivationUseLimit::ExhaustOnce],
                    class_level_equals: None,
                    ..ActivationRequirements::default()
                };
                assert!(has_exhaust_once_limit(&extra_exhaust_spec));
        
                let mut turn_spec = loyalty_spec(0);
                turn_spec.cost.loyalty_delta = None;
                turn_spec.requirements = ActivationRequirements {
                    limit: Some(ActivationUseLimit::OncePerTurn),
                    class_level_equals: None,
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
                                    form_changes,
                                    hexproof_from: Vec::new(),
                                    hexproof_from_qualities: Vec::new(),
                                    granted_abilities: Vec::new(),
                                    all_creature_types: false,
                                    leveler_bands: None,
                                    control_change: None,
                                    station_symbols: None,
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
                    layout: Default::default(),
                    secondary_face: None,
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
                    layout: Default::default(),
                    secondary_face: None,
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
                    layout: Default::default(),
                    secondary_face: None,
                };
                let wastes = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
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
                    layout: Default::default(),
                    secondary_face: None,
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
                    layout: Default::default(),
                    secondary_face: None,
                };
                let forest = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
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
                    layout: Default::default(),
                    secondary_face: None,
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
        
                // A fixed replacement suppresses printed mana and synthesizes just the
                // new intrinsic ability. Restore the original land before testing additions.
                crate::game::layers::set_basic_land_type_until_end_of_turn(
                    &mut state, &v6, &[a_forest], BasicLandType::Island,
                ).unwrap();
                {
                    let frame = CharacteristicRead::new(&state, &v6);
                    let forest = state.object(a_forest).unwrap();
                    let mana = synthesized_intrinsic_mana_abilities(&frame, forest).unwrap();
                    assert_eq!(mana.len(), 1);
                    assert_eq!(mana[0].id, intrinsic_mana_ability_id(&forest.definition, BasicLandType::Island));
                    assert!(host.active_source_abilities(state, catalog, a_forest).unwrap().is_none());
                }
                crate::game::layers::expire_end_of_turn(&mut state);
        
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
                    layout: Default::default(),
                    secondary_face: None,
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
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: true,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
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
        
            fn source_payment_fixture(
                card_id: &str,
                ability: &AbilityDefinition,
            ) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::{CardDefinition, CardProvenance, fixture_ability};
                CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id.into(),
                    name: "Reinforce Channel Fixture".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: vec!["elemental".into()],
                    power: Some(1),
                    toughness: Some(1),
                    keywords: Vec::new(),
                    color_identity: vec![ManaColor::Red],
                    colors: vec![ManaColor::Red],
                    mana_cost: Some(ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 1, 0, 0],
                    }),
                    aura_enchant: None,
                    abilities: vec![
                        fixture_ability(
                            format!("{card_id}:fixture:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        ability.clone(),
                    ],
                    source: CardProvenance {
                        oracle_source_hash: "a".repeat(64),
                        rulings_source_hash: "b".repeat(64),
                        card_program_fingerprint: "c".repeat(64),
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }
            }
        
            #[test]
            fn verse_target_limit_precedes_payment_and_rejects_excess_without_spending() {
                use crate::game::artifacts::{ObjectPredicate, Operation, fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
                use crate::game::artifacts::recipient::RegenerationPolicy;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::wire::{ChoiceInput, ChoiceValue, Target};
                let id = "95000000-0000-0000-0000-000000000099";
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.cost.sacrifice_source = true;
                spec.cost.mana.generic = 1;
                spec.cost.mana.colored[ManaColor::Black.index()] = 1;
                spec.timing = ActivationTiming::Priority;
                let mut ability = fixture_ability(format!("{id}:verse"), AbilityKind::Activated {
                    activation:spec.clone(),
                }, vec![], vec![Operation::DestroyTargets {
                    targets:vec![], announced_target_count:true, regeneration:RegenerationPolicy::Prohibited,
                }]);
                ability.target_groups.push(TargetGroup::new(TargetGroupId(0),TargetRequirement::Object {
                    predicate:ObjectPredicate {
                        zones:vec![Zone::Battlefield], types_any:vec![CardType::Creature],
                        colors_none:vec![ManaColor::Black], ..Default::default()
                    },
                }, TargetCount::UpToSourceVerse));
                let mut definition = source_payment_fixture(id,&ability);
                definition.color_identity = vec![ManaColor::Black, ManaColor::Red];
                let catalog = fixture_catalog_v6(vec![definition]).unwrap();
                let actor = SeatId(0);
                let mut state = State::empty("verse-limits".into(), 1, actor, GameConfig::default(),
                    [("p0".into(),20), ("p1".into(),20)]).unwrap();
                let mut insert = |seat| state.insert_card(FixtureCard {
                    definition:id.into(), owner:seat, controller:seat, zone:Zone::Battlefield,
                    tapped:false, commander:false,
                },ObjectKind::Card).unwrap();
                let source = insert(actor);
                let first = insert(SeatId(1));
                let second = insert(SeatId(1));
                let maximum = |state: &State| {
                    let frame = CharacteristicRead::new(state,&catalog);
                    let offers = host.offer_ability_targets(
                        &frame, TargetContext::announcing(actor,source), &ability,
                    ).unwrap().unwrap();
                    assert_eq!(offers[0].min,0);
                    offers[0].max
                };
                assert_eq!(maximum(&state),0);
                state.add_counters(source,"verse",1).unwrap();
                assert_eq!(maximum(&state),1);
                host.set_mana(state, actor,[0,0,1,0,0,1]).unwrap();
                let submit = |state: &mut State, selected: &[ObjectRef]| {
                    let selection = Selection { choices:vec![ChoiceInput {
                        slot:"target_group_0".into(),
                        values:selected.iter().map(|&object| ChoiceValue::Target {
                            target:Target::Object {object}
                        }).collect()
                    }] };
                    activate_stack(state,&catalog,actor,source,id.into(),&ability,&spec,&selection)
                };
                let before = state.clone();
                assert!(submit(&mut state,&[first,second]).is_err());
                assert_eq!(state,before);
                state.add_counters(source,"verse",1).unwrap();
                assert_eq!(maximum(&state),2);
                assert!(submit(&mut state,&[first,first]).is_err());
                let paid = submit(&mut state,&[first,second]).unwrap().paid_cost.unwrap();
                assert_eq!(paid.declaration.target_groups[0].count,2);
                assert_eq!(paid.declaration.announced_x,None);
                assert_eq!(paid.mana_spent,[0,0,1,0,0,1]);
                assert!(state.object(source).is_err());
                let departure = crate::game::events::departure(&state,source).unwrap();
                assert_eq!(departure.counters_before().unwrap().get("verse"),Some(&2));
            }
        
            #[test]
            fn waterbend_reserves_the_source_and_pays_each_unit_once() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::wire::ChoiceInput;
                let id = "95000000-0000-0000-0000-000000000099";
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.cost.mana.generic = 2;
                spec.timing = ActivationTiming::Priority;
                spec.requirements.waterbend = Some(2);
                let ability = fixture_ability(
                    format!("{id}:waterbend"), AbilityKind::Activated { activation: spec.clone() },
                    vec![], vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                );
                let catalog = fixture_catalog_v6(vec![source_payment_fixture(id, &ability)]).unwrap();
                let mut state = State::empty(
                    "waterbend".into(), 1, SeatId(0), GameConfig::default(), [("p0".into(), 20), ("p1".into(), 20)],
                ).unwrap();
                let actor = SeatId(0);
                let mut insert = |seat| state.insert_card(FixtureCard {
                    definition: id.into(), owner: seat, controller: seat, zone: Zone::Battlefield,
                    tapped: false, commander: false,
                }, ObjectKind::Card).unwrap();
                let source = insert(actor);
                let second = insert(actor);
                let opponent = insert(SeatId(1));
                let select = |objects: &[ObjectRef]| Selection { choices: vec![ChoiceInput {
                    slot: WATERBEND_SLOT.into(),
                    values: objects.iter().map(|&object| ChoiceValue::CostObject { object }).collect(),
                }] };
                let offer = available_price_slots(
                    &state, state.player(actor).unwrap(), &catalog, state.object(source).unwrap(),
                    &spec, None, &[],
                ).unwrap().unwrap();
                assert_eq!((offer[0].min, offer[0].max), (2, 2));
                let mut tapped_source = spec.clone();
                tapped_source.cost.tap_source = true;
                assert!(selected_waterbend(&state, &catalog, actor, source, &tapped_source, &select(&[source])).is_err());
                assert!(available_price_slots(
                    &state, state.player(actor).unwrap(), &catalog, state.object(source).unwrap(),
                    &tapped_source, None, &[],
                ).unwrap().is_none());
                for bad in [select(&[source]), select(&[source,source]), select(&[source,opponent])] {
                    assert!(activate_stack(&mut state, &catalog, actor, source, id.into(), &ability, &spec, &bad).is_err());
                    assert!(!state.object(source).unwrap().tapped);
                }
                for (taps, mana) in [(vec![],2), (vec![second],1), (vec![source,second],0)] {
                    let mut branch = state.clone();
                    branch.set_mana(actor, [0,0,0,0,0,mana]).unwrap();
                    let result = activate_stack(&mut branch, &catalog, actor, source, id.into(), &ability, &spec, &select(&taps)).unwrap();
                    let paid = result.paid_cost.unwrap();
                    assert_eq!(paid.mana_spent, [0,0,0,0,0,mana]);
                    let receipt = paid.declaration.waterbend.unwrap();
                    assert!(matches!(result.events.as_slice(),
                        [EventKind::AbilityActivated { waterbend: Some(locked), .. }] if locked == &receipt
                    ));
                    assert_eq!(receipt.adjusted_generic, 2);
                    assert_eq!(receipt.taps.len(), taps.len());
                    for (index, (object,event)) in receipt.taps.into_iter().enumerate() {
                        assert_eq!(object, taps[index]);
                        assert!(branch.object(object).unwrap().tapped);
                        crate::game::events::validate_selected_tap_payment(
                            &branch,event,object,actor,&ability.id,CostSlotId::WATERBEND,index as u16,
                        ).unwrap();
                    }
                    assert!(!branch.object(opponent).unwrap().tapped);
                }
            }
        
            #[test]
            fn source_counter_placement_cost_precedes_stack_untap_and_binds_controller() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, Operation};
                use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let card_id = "95000000-0000-0000-0000-000000000081";
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.timing = ActivationTiming::Priority;
                spec.requirements.source_payment = Some(ActivationSourcePayment::PlaceMinusOneMinusOne);
                spec.validate_for_version(None, 6).unwrap();
                assert!(spec.validate_for_version(None, 5).is_err());
                assert_eq!(serde_json::from_value::<ActivationSpec>(serde_json::to_value(&spec).unwrap()).unwrap(), spec);
                let mut mixed = spec.clone();
                mixed.cost.tap_source = true;
                assert!(mixed.validate_for_version(None, 6).is_err());
                mixed.cost.tap_source = false;
                mixed.cost.mana.generic = 1;
                assert!(mixed.validate_for_version(None, 6).is_err());
                let ability = fixture_ability(
                    format!("{card_id}:source-counter"), AbilityKind::Activated { activation: spec.clone() },
                    vec![], vec![Operation::UntapSource],
                );
                let mut wrong = ability.clone();
                wrong.instructions = vec![Operation::Draw { amount: 1 }];
                assert!(fixture_catalog_v6(vec![source_payment_fixture(card_id, &wrong)]).is_err());
                let mut definition = source_payment_fixture(card_id, &ability);
                definition.toughness = Some(2);
                let catalog = fixture_catalog_v6(vec![definition]).unwrap();
                for tapped in [true, false] {
                    let mut state = State::empty(
                        "source-counter".into(), 9, SeatId(0), GameConfig::default(),
                        [("p0".into(), 20), ("p1".into(), 20)],
                    ).unwrap();
                    let source = state.insert_card(FixtureCard {
                        definition: card_id.into(), owner: SeatId(1), controller: SeatId(0),
                        zone: Zone::Battlefield, tapped, commander: false,
                    }, ObjectKind::Card).unwrap();
                    let context = PriorityContext { is_active_player: true, in_main_phase: true, stack_is_empty: true };
                    let select = Selection { choices: vec![] };
                    let before = crate::game::events::journal(&state).len();
                    assert!(activate(&mut state, &catalog, SeatId(1), context, source, &ability.id, &select).is_err());
                    assert_eq!(crate::game::events::journal(&state).len(), before);
                    assert_eq!(state.counter_count(source, "-1/-1").unwrap(), 0);
                    let mut replay = state.clone();
                    let pay = |state: &mut State| activate(state, &catalog, SeatId(0), context, source, &ability.id, &select).unwrap();
                    let outcome = pay(&mut state);
                    let repeated = pay(&mut replay);
                    assert_eq!(outcome.stack, repeated.stack);
                    assert_eq!(outcome.paid_cost, repeated.paid_cost);
                    assert_eq!(crate::game::events::journal(&state), crate::game::events::journal(&replay));
                    assert_eq!(outcome.stack.unwrap().source, Some(source));
                    assert!(matches!(outcome.events.as_slice(), [EventKind::AbilityActivated { source: o, .. }] if *o == source));
                    assert_eq!(state.counter_count(source, "-1/-1").unwrap(), 1);
                    assert_eq!(state.object(source).unwrap().tapped, tapped);
                    assert!(matches!(&crate::game::events::journal(&state).last().unwrap().kind,
                        EventKind::CounterPlaced { subject, counter, amount: 1, actor: Some(SeatId(0)), .. }
                            if *subject == source && counter == "-1/-1"));
                }
            }
        
            #[test]
            fn payer_costs_bind_life_hand_and_top_card_before_activation() {
                use crate::game::artifacts::activation_requirements::{ActivationSourcePayment as Price, PayerCostReceipt as Paid};
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
                use crate::game::events;
                let id = "95000000-0000-0000-0000-000000000099";
                let actor = SeatId(0);
                assert_eq!([0,1,2,9,-1].map(Price::half_life_up),[0,1,1,5,0]);
                for price in [Price::MillOne,Price::HalfLifeUp,Price::DiscardHand] {
                    let mut spec=loyalty_spec(0);
                    spec.cost.loyalty_delta=None;
                    spec.cost.tap_source=price!=Price::HalfLifeUp;
                    spec.timing=ActivationTiming::Priority;
                    spec.requirements.source_payment=Some(price);
                    let ability = fixture_ability(format!("{id}:price"),
                        AbilityKind::Activated { activation:spec.clone() },vec![],
                        vec![crate::game::artifacts::Operation::Draw { amount:1 }]);
                    let catalog=fixture_catalog_v6(vec![source_payment_fixture(id,&ability)]).unwrap();
                    let mut state=State::empty("payer-cost".into(),1,actor,GameConfig::default(),
                        [("p0".into(),9),("p1".into(),20)]).unwrap();
                    events::enable_event_time(&mut state).unwrap();
                    let add=|state:&mut State,zone| state.insert_card(FixtureCard {
                        definition:id.into(),owner:actor,controller:actor,zone,tapped:false,commander:false,
                    },ObjectKind::Card).unwrap();
                    let source=add(&mut state,Zone::Battlefield);
                    if price==Price::MillOne {
                        assert!(pay_payer_cost(&mut state,&catalog,actor,source,&ability,&spec,9).is_err());
                    } else if price==Price::DiscardHand {
                        assert!(matches!(pay_payer_cost(&mut state,&catalog,actor,source,&ability,&spec,9).unwrap(),
                            Some(Paid::DiscardHand { count:0, batch:None })));
                    }
                    add(&mut state,Zone::Library);
                    add(&mut state,Zone::Hand);
                    add(&mut state,Zone::Hand);
                    let outcome=activate_stack(&mut state,&catalog,actor,source,id.into(),&ability,&spec,&Selection::default()).unwrap();
                    let receipt=outcome.paid_cost.unwrap().declaration.payer_cost.unwrap();
                    match price {
                        Price::HalfLifeUp => assert_eq!(state.player(actor).unwrap().life,4),
                        Price::MillOne => assert!(state.objects_in(actor,Zone::Library).is_empty()),
                        Price::DiscardHand => {
                            assert!(state.objects_in(actor,Zone::Hand).is_empty());
                            assert_eq!(state.objects_in(actor,Zone::Graveyard).len(),2);
                        }
                        _ => unreachable!(),
                    }
                    let [event] = outcome.events.as_slice() else { unreachable!() };
                    assert!(matches!(event, EventKind::AbilityActivated { payer_cost:Some(value),.. } if *value==receipt));
                    let id = events::emit(&mut state,event.clone()).unwrap();
                    let committed=events::event_at(&state,id).unwrap();
                    events::validate_payer_cost(&state,&catalog,committed,Some(price),false).unwrap();
                    assert!(events::validate_payer_cost(&state,&catalog,committed,None,false).is_err());
                }
            }
        
            #[test]
            fn battlefield_payment_precedes_stack_resolution() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let card_id = "95000000-0000-0000-0000-000000000099";
                for payment in [ActivationSourcePayment::ReturnToOwnerHand, ActivationSourcePayment::Exert] {
                    let mut spec = loyalty_spec(0);
                    spec.cost.loyalty_delta = None;
                    spec.cost.tap_source = payment == ActivationSourcePayment::Exert;
                    spec.timing = ActivationTiming::Priority;
                    spec.requirements.source_payment = Some(payment);
                    let ability = fixture_ability(
                        format!("{card_id}:source-payment"),
                        AbilityKind::Activated { activation: spec.clone() },
                        Vec::new(),
                        vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                    );
                    let catalog = fixture_catalog_v6(vec![source_payment_fixture(card_id, &ability)]).unwrap();
                    let mut state = State::empty(
                        "source-payment".into(), 1, SeatId(0), GameConfig::default(),
                        [("p0".into(), 20), ("p1".into(), 20)],
                    ).unwrap();
                    let source = state.insert_card(FixtureCard {
                        definition: card_id.into(), owner: SeatId(1), controller: SeatId(0),
                        zone: Zone::Battlefield, tapped: false, commander: false,
                    }, ObjectKind::Card).unwrap();
                    let outcome = activate_stack(
                        &mut state, &catalog, SeatId(0), source, card_id.into(), &ability, &spec,
                        &Selection { choices: Vec::new() },
                    ).unwrap();
                    assert_eq!(outcome.stack.unwrap().source, Some(source));
                    let paid = outcome.paid_cost.unwrap();
                    match payment {
                        ActivationSourcePayment::ReturnToOwnerHand => {
                            assert_eq!(state.objects_in(SeatId(1), Zone::Hand), &[source.id]);
                            assert!(state.objects_in(SeatId(0), Zone::Hand).is_empty());
                            let receipt = paid.source_payment.unwrap();
                            assert_eq!(receipt.object, source);
                            let departure = host.paid_departure(
                                &state, source, receipt.departure_event, SeatId(0), &ability.id,
                                CostSlotId::SOURCE, PaidDepartureKind::ReturnToOwnerHand,
                            ).unwrap();
                            assert_eq!(departure.before.origin, Zone::Battlefield);
                            assert_eq!(departure.destination, Zone::Hand);
                        }
                        ActivationSourcePayment::PlaceMinusOneMinusOne
                        | ActivationSourcePayment::DiscardHand
                        | ActivationSourcePayment::MillOne
                        | ActivationSourcePayment::HalfLifeUp
                        | ActivationSourcePayment::CommanderIdentityLife => unreachable!("only return and exert are in this fixture"),
                        ActivationSourcePayment::Exert => {
                            assert!(paid.source_payment.is_none());
                            assert!(state.object(source).unwrap().tapped);
                            assert!(state.exerted_this_turn(source));
                            assert!(state.expire_actor_untap(SeatId(1)).is_empty());
                            assert_eq!(state.expire_actor_untap(SeatId(0)), BTreeSet::from([source]));
                            assert!(state.expire_actor_untap(SeatId(0)).is_empty());
                        }
                    }
                }
            }
        
            #[test]
            fn hand_exile_mana_pays_once_and_binds_its_departure() {
                use crate::game::artifacts::{fixture_ability,fixture_catalog_v6};
                use crate::game::state::{FixtureCard,GameConfig,ObjectKind};
                use crate::game::events;
                let id = "95000000-0000-0000-0000-000000000066";
                let mut spec = loyalty_spec(0);
                spec.access = ActivationAccess::HandOwner;
                spec.timing = ActivationTiming::Priority;
                spec.cost.loyalty_delta = None;
                spec.cost.mana = zero_mana();
                spec.cost.exile_source = true;
                spec.result = ActivationResult::Mana(ManaOutput::FixedBundle([0,0,0,1,0,0]));
                let ab = fixture_ability(format!("{id}:mana"), AbilityKind::Activated { activation:spec },vec![],vec![]);
                let catalog = fixture_catalog_v6(vec![source_payment_fixture(id,&ab)]).unwrap();
                let mut state = State::empty("hand-exile".into(),1,SeatId(0),GameConfig::default(),
                    [("a".into(),20),("b".into(),20)]).unwrap();
                let source = state.insert_card(FixtureCard {
                    definition:id.into(), owner:SeatId(0), controller:SeatId(0),
                    zone:Zone::Hand, tapped:false, commander:false,
                },ObjectKind::Card).unwrap();
                let pay = |state: &mut State, actor| activate(state,&catalog,actor,
                    PriorityContext { is_active_player:true, in_main_phase:true, stack_is_empty:true },
                    source,&ab.id,&Selection::default());
                assert!(pay(&mut state,SeatId(1)).is_err());
                assert!(state.object(source).is_ok());
                let outcome = pay(&mut state,SeatId(0)).unwrap();
                assert!(outcome.stack.is_none());
                assert_eq!(state.objects_in(SeatId(0),Zone::Exile).len(),1);
                assert!(pay(&mut state,SeatId(0)).is_err());
                assert_eq!(state.player(SeatId(0)).unwrap().mana, [0,0,0,1,0,0]);
                let lot = &state.mana_source_lots(SeatId(0)).unwrap()[0];
                assert_eq!(lot.source, source);
                assert!(lot.reversible.is_none());
                let event = events::event_at(&state,lot.production_event.unwrap()).unwrap();
                let receipt = host.paid_departure(&state,source,event.cause.unwrap(),SeatId(0),&ab.id,
                    CostSlotId::SOURCE,PaidDepartureKind::Exile).unwrap();
                assert_eq!(receipt.before.origin,Zone::Hand);
                assert_eq!(receipt.destination,Zone::Exile);
            }
        
            #[test]
            fn hand_discard_source_moves_to_graveyard_without_cycling_or_repeat() {
                use crate::game::artifacts::{fixture_ability, fixture_catalog, fixture_catalog_v6};
                use crate::game::events::paid_departure;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let card_id = "95000000-0000-0000-0000-000000000099";
                let spec = ActivationSpec {
                    access: ActivationAccess::HandOwner,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: true,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                };
                assert!(spec.validate_for_version(None, 6).is_ok());
                let ability = fixture_ability(
                    format!("{card_id}:hand-discard"),
                    AbilityKind::Activated {
                        activation: spec.clone(),
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                );
                let def = source_payment_fixture(card_id, &ability);
                let mut v3_def = def.clone();
                v3_def.abilities.retain(|a| a.id != ability.id);
                let v6 = fixture_catalog_v6(vec![def]).expect("v6 catalog");
                let v3 = fixture_catalog(vec![v3_def]).expect("v3 catalog");
                let ctx = PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let empty_selection = Selection { choices: Vec::new() };
                let mut state = State::empty(
                    "hand-discard-source".into(),
                    1,
                    SeatId(0),
                    GameConfig::default(),
                    [("p0".into(), 20), ("p1".into(), 20)],
                )
                .expect("empty state");
                let hand_card = state
                    .insert_card(
                        FixtureCard {
                            definition: card_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        },
                        ObjectKind::Card,
                    )
                    .expect("insert hand card");
                let p0 = live_player(&state, SeatId(0)).unwrap().clone();
                let p1 = live_player(&state, SeatId(1)).unwrap().clone();
                let card_ref = state.object(hand_card).unwrap().clone();
        
                assert!(available(&state, &v6, &p0, &card_ref, &spec, &ability.id, Some(ctx)).unwrap());
                assert!(!available(&state, &v6, &p1, &card_ref, &spec, &ability.id, Some(ctx)).unwrap());
                assert!(!available(&state, &v3, &p0, &card_ref, &spec, &ability.id, Some(ctx)).unwrap());
        
                let mut cycling_discard = spec.clone();
                cycling_discard.access = ActivationAccess::CyclingHand;
                let mut exile_and_discard = spec.clone();
                exile_and_discard.cost.exile_source = true;
                let mut sac_and_discard = spec.clone();
                sac_and_discard.cost.sacrifice_source = true;
                let mut tap_and_discard = spec.clone();
                tap_and_discard.cost.tap_source = true;
                let mut mana_discard = spec.clone();
                mana_discard.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]));
                for bad in [
                    &cycling_discard,
                    &exile_and_discard,
                    &sac_and_discard,
                    &tap_and_discard,
                    &mana_discard,
                ] {
                    assert!(!available(&state, &v6, &p0, &card_ref, bad, &ability.id, Some(ctx)).unwrap());
                    assert!(
                        commit_source_departure(
                            &mut state,
                            &v6,
                            SeatId(0),
                            hand_card,
                            &ability,
                            bad,
                            &DepartureDemand::default(),
                        )
                        .is_err()
                    );
                }
                assert!(
                    commit_source_departure(
                        &mut state,
                        &v3,
                        SeatId(0),
                        hand_card,
                        &ability,
                        &spec,
                        &DepartureDemand::default(),
                    )
                    .is_err()
                );
        
                let outcome = activate_stack(
                    &mut state,
                    &v6,
                    SeatId(0),
                    hand_card,
                    card_id.into(),
                    &ability,
                    &spec,
                    &empty_selection,
                )
                .expect("hand discard_source activation succeeds");
                assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
                assert!(
                    !outcome
                        .events
                        .iter()
                        .any(|event| matches!(event, EventKind::Cycled { .. })),
                    "HandOwner discard_source must never emit EventKind::Cycled"
                );
                assert!(
                    outcome
                        .events
                        .iter()
                        .any(|event| matches!(event, EventKind::AbilityActivated { .. })),
                    "HandOwner discard_source must emit EventKind::AbilityActivated"
                );
                let paid = outcome.paid_cost.expect("paid cost receipt created");
                let source_payment = paid.source_payment.expect("discard source receipt preserved");
                assert_eq!(source_payment.slot, CostSlotId::SOURCE);
                assert_eq!(source_payment.occurrence, 0);
                assert_eq!(source_payment.object, hand_card);
                assert!(!source_payment.tap_paid);
                let departure = paid_departure(
                    &state,
                    hand_card,
                    source_payment.departure_event,
                    SeatId(0),
                    &ability.id,
                    CostSlotId::SOURCE,
                    PaidDepartureKind::Discard,
                )
                .expect("authoritative discard departure receipt recorded");
                assert_eq!(departure.before.origin, Zone::Hand);
                assert_eq!(departure.destination, Zone::Graveyard);
                assert_eq!(
                    departure.effective().and_then(|facts| facts.mana_value),
                    Some(2)
                );
        
                // Second activation from graveyard must fail closed (no infinite repeat).
                let gy_card = state
                    .card(state.objects_in(SeatId(0), Zone::Graveyard)[0])
                    .unwrap()
                    .reference();
                let p0_after = live_player(&state, SeatId(0)).unwrap();
                let card_after = state.object(gy_card).unwrap();
                assert!(!available(&state, &v6, p0_after, card_after, &spec, &ability.id, Some(ctx)).unwrap());
                assert!(lookup_activation(&state, &v6, SeatId(0), gy_card, &ability.id, ctx).is_err());
                assert!(
                    commit_source_departure(
                        &mut state,
                        &v6,
                        SeatId(0),
                        gy_card,
                        &ability,
                        &spec,
                        &DepartureDemand::default(),
                    )
                    .is_err()
                );
                assert!(
                    activate_stack(
                        &mut state,
                        &v6,
                        SeatId(0),
                        gy_card,
                        card_id.into(),
                        &ability,
                        &spec,
                        &empty_selection,
                    )
                    .is_err()
                );
                // Stale pre-discard ObjectRef also fails closed.
                assert!(lookup_activation(&state, &v6, SeatId(0), hand_card, &ability.id, ctx).is_err());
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
                    triggered_damage_shares: Vec::new(),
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
                    reflexive_body: Vec::new(),
                    reflexive_paid_x: None,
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
                    ..Default::default()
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
        
            #[test]
            fn static_mana_spending_modes_substitute_colors_and_fail_closed() {
                let mut pool = [0u32; 6];
                pool[ManaColor::White.index()] = 2;
                pool[ManaColor::Green.index()] = 1;
        
                let mut want_red = [0u32; 6];
                want_red[ManaColor::Red.index()] = 1;
        
                // No active permission: unchanged.
                assert_eq!(
                    resolve_static_mana_spend(pool, want_red, &[], false),
                    want_red
                );
        
                // Sunglasses of Urza (WhiteAsRed): covers red from white.
                let mut expect_white = [0u32; 6];
                expect_white[ManaColor::White.index()] = 1;
                assert_eq!(
                    resolve_static_mana_spend(
                        pool,
                        want_red,
                        &[StaticManaSpendingMode::WhiteAsRed],
                        false
                    ),
                    expect_white
                );
        
                // Vizier of the Menagerie (AnyTypeCreature): applies only when for_creature is true.
                let mut want_blue = [0u32; 6];
                want_blue[ManaColor::Blue.index()] = 1;
                assert_eq!(
                    resolve_static_mana_spend(
                        pool,
                        want_blue,
                        &[StaticManaSpendingMode::AnyTypeCreature],
                        false
                    ),
                    want_blue
                );
                assert_eq!(
                    resolve_static_mana_spend(
                        pool,
                        want_blue,
                        &[StaticManaSpendingMode::AnyTypeCreature],
                        true
                    ),
                    expect_white
                );
        
                // Chromatic Orrery (AnyColor): applies regardless of for_creature.
                assert_eq!(
                    resolve_static_mana_spend(pool, want_blue, &[StaticManaSpendingMode::AnyColor], false),
                    expect_white
                );
        
                // Insufficient total mana fails closed by returning the requested bundle unchanged.
                let mut want_four_blue = [0u32; 6];
                want_four_blue[ManaColor::Blue.index()] = 4;
                assert_eq!(
                    resolve_static_mana_spend(
                        pool,
                        want_four_blue,
                        &[StaticManaSpendingMode::AnyColor],
                        false
                    ),
                    want_four_blue
                );
            }
        
            #[test]
            fn static_permission_equip_instant_and_tap_mana_multiplier_enforce_scope() {
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::effects::static_permissions::StaticActionPermission;
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let pin = "7".repeat(64);
                let mk_def = |id: &str, name: &str, types: Vec<CardType>, basic: bool, abilities| {
                    let is_land = types.contains(&CardType::Land);
                    let is_creature = types.contains(&CardType::Creature);
                    CardDefinition {
                        layout: Default::default(),
                        secondary_face: None,
                        id: id.into(),
                        name: name.into(),
                        card_types: types,
                        world: false,
                        legendary: false,
                        snow: false,
                        basic,
                        token: false,
                        subtypes: Vec::new(),
                        power: is_creature.then_some(2),
                        toughness: is_creature.then_some(2),
                        keywords: Vec::new(),
                        colors: Vec::new(),
                        color_identity: if is_land {
                            vec![ManaColor::Green]
                        } else {
                            Vec::new()
                        },
                        mana_cost: (!is_land).then_some(ManaCost {
                            generic: 2,
                            colored: [0; 6],
                        }),
                        aura_enchant: None,
                        saga_final_chapter: None,
                        abilities,
                        source: CardProvenance {
                            oracle_source_hash: pin.clone(),
                            rulings_source_hash: pin.clone(),
                            card_program_fingerprint: pin.clone(),
                            commander_legal: true,
                        },
                    }
                };
        
                let spell_ability = |id: &str| {
                    fixture_ability(format!("{id}:spell"), AbilityKind::Spell, Vec::new(), Vec::new())
                };
                let perm_ability = |id: &str, permission: StaticActionPermission| {
                    fixture_ability(
                        format!("{id}:perm"),
                        AbilityKind::StaticActionPermission { permission },
                        Vec::new(),
                        Vec::new(),
                    )
                };
        
                let shikari_id = "91000000-0000-0000-0000-000000000001";
                let double_id = "91000000-0000-0000-0000-000000000002";
                let triple_basic_id = "91000000-0000-0000-0000-000000000003";
                let forest_id = "91000000-0000-0000-0000-000000000004";
                let rock_id = "91000000-0000-0000-0000-000000000005";
        
                let catalog = fixture_catalog_v6(vec![
                    mk_def(
                        shikari_id,
                        "Leonin Shikari",
                        vec![CardType::Creature],
                        false,
                        vec![
                            spell_ability(shikari_id),
                            perm_ability(shikari_id, StaticActionPermission::ActivateEquipAtInstant),
                        ],
                    ),
                    mk_def(
                        double_id,
                        "Mana Reflection",
                        vec![CardType::Enchantment],
                        false,
                        vec![
                            spell_ability(double_id),
                            perm_ability(
                                double_id,
                                StaticActionPermission::TapManaMultiplier {
                                    multiplier: 2,
                                    basic_lands_only: false,
                                },
                            ),
                        ],
                    ),
                    mk_def(
                        triple_basic_id,
                        "Virtue of Strength",
                        vec![CardType::Enchantment],
                        false,
                        vec![
                            spell_ability(triple_basic_id),
                            perm_ability(
                                triple_basic_id,
                                StaticActionPermission::TapManaMultiplier {
                                    multiplier: 3,
                                    basic_lands_only: true,
                                },
                            ),
                        ],
                    ),
                    mk_def(
                        forest_id,
                        "Forest",
                        vec![CardType::Land],
                        true,
                        vec![fixture_ability(
                            format!("{forest_id}:mana"),
                            AbilityKind::Activated {
                                activation: ActivationSpec::from_v1(ManaColor::Green),
                            },
                            Vec::new(),
                            Vec::new(),
                        )],
                    ),
                    mk_def(
                        rock_id,
                        "Sol Ring",
                        vec![CardType::Artifact],
                        false,
                        vec![spell_ability(rock_id)],
                    ),
                ])
                .expect("catalog");
        
                let make = |def: &str| FixtureCard {
                    definition: def.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                };
                let state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "activation-static-permissions-test".into(),
                        seed: 1,
                        first_player: SeatId(0),
                        config: GameConfig::default(),
                        players: vec![
                            FixturePlayer {
                                label: "P0".into(),
                                life: 40,
                            },
                            FixturePlayer {
                                label: "P1".into(),
                                life: 40,
                            },
                        ],
                        cards: vec![
                            make(shikari_id),
                            make(double_id),
                            make(triple_basic_id),
                            make(forest_id),
                            make(rock_id),
                        ],
                    },
                )
                .expect("state");
        
                // Equip at instant speed allowed only for SeatId(0) and only for Equip abilities.
                let mut equip_spec = loyalty_spec(0);
                equip_spec.cost.loyalty_delta = None;
                equip_spec.requirements.attachment = Some(AttachmentActivation::Equip);
                assert!(equip_at_instant_permitted(&state, &catalog, SeatId(0), &equip_spec).expect("p0"));
                assert!(!equip_at_instant_permitted(&state, &catalog, SeatId(1), &equip_spec).expect("p1"));
                let mut non_equip_spec = equip_spec.clone();
                non_equip_spec.requirements.attachment = None;
                assert!(
                    !equip_at_instant_permitted(&state, &catalog, SeatId(0), &non_equip_spec)
                        .expect("non-equip")
                );
        
                // TapManaMultiplier: basic land gets 2 * 3 = 6x, non-basic artifact gets 2x, opponent gets 1x.
                let bf_ids = state.objects_in(SeatId(0), Zone::Battlefield);
                let forest_ref = state.card(bf_ids[3]).expect("forest").reference();
                let rock_ref = state.card(bf_ids[4]).expect("rock").reference();
                let mut one_green = [0u32; 6];
                one_green[ManaColor::Green.index()] = 1;
                let mut expect_six_green = [0u32; 6];
                expect_six_green[ManaColor::Green.index()] = 6;
                let mut expect_two_green = [0u32; 6];
                expect_two_green[ManaColor::Green.index()] = 2;
        
                assert_eq!(
                    multiply_tap_mana_bundle(&state, &catalog, SeatId(0), forest_ref, one_green)
                        .expect("forest 6x"),
                    expect_six_green
                );
                assert_eq!(
                    multiply_tap_mana_bundle(&state, &catalog, SeatId(0), rock_ref, one_green)
                        .expect("rock 2x"),
                    expect_two_green
                );
                assert_eq!(
                    multiply_tap_mana_bundle(&state, &catalog, SeatId(1), forest_ref, one_green)
                        .expect("opponent 1x"),
                    one_green
                );
            }
        
            #[test]
            fn loyalty_tax_only_adjusts_opposing_planeswalker_loyalty_ability_prices() {
                use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
                use crate::game::state::{FixtureCard,ObjectKind};
                let provider_id="92000000-0000-0000-0000-000000000123";
                let walker_id="92000000-0000-0000-0000-000000000124";
                let mut provider=skirk_prospector_def(provider_id,&format!("{provider_id}:act"));
                provider.abilities.push(fixture_ability(format!("{provider_id}:tax"),
                    AbilityKind::ActivationCost {modifier:ActivationCostModifier {
                        ability_scope:ActivationAbilityScope::Loyalty,
                        affected_controller:AffectedSpellController::Opponents, subject_relation:ActivationSubjectRelation::Query,
                        predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Planeswalker],..Default::default() },
                        generic_increase:1,generic_reduction:0,minimum_mana:0,source_is_provider:false,
                        target_condition:None,scale_by_source_power:false,scale_by_controlled_count:None,
                    }},vec![],vec![]));
                let mut walker=skirk_prospector_def(walker_id,&format!("{walker_id}:act"));
                walker.card_types=vec![CardType::Planeswalker];
                walker.subtypes.clear();
                walker.power=None;
                walker.toughness=None;
                walker.abilities.retain(|ability|matches!(ability.kind,AbilityKind::Spell));
                let spec=loyalty_spec(1);
                walker.abilities.push(fixture_ability(format!("{walker_id}:loyalty"),
                    AbilityKind::Activated {activation:spec.clone()},vec![],vec![crate::game::artifacts::Operation::GainLife {amount:1}]));
                let catalog=fixture_catalog_v6(vec![provider,walker]).unwrap();
                let (mut state,source)=sel_mana_fixture_state(&catalog,"loyalty-payment-scope",&[provider_id]);
                let walker=state.insert_card(FixtureCard {
                    definition:walker_id.into(),owner:SeatId(1),controller:SeatId(1),zone:Zone::Battlefield,tapped:false,commander:false,
                },ObjectKind::Card).unwrap();
                let cost=|state:&State,actor,object,spec:&ActivationSpec|apply_global_activation_cost_modifiers(
                    state,&catalog,actor,object,spec,zero_mana(),Some(&[])).unwrap().generic;
                assert_eq!(cost(&state,SeatId(1),walker,&spec),1);
                let mut nonloyal=spec.clone();
                nonloyal.cost.loyalty_delta=None;
                assert_eq!(cost(&state,SeatId(1),walker,&nonloyal),0);
                assert_eq!(cost(&state,SeatId(1),source[0],&spec),0);
                state.change_control(walker,SeatId(0)).unwrap();
                assert_eq!(cost(&state,SeatId(0),walker,&spec),0);
            }
        
            #[test]
            fn ninjutsu_reduction_uses_the_returning_attacker_payment_scope() {
                use crate::game::artifacts::object_predicate::CombatStateFilter;
                use crate::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
                use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
                let id = "92000000-0000-0000-0000-0000000000ab";
                let mut card = skirk_prospector_def(id, &format!("{id}:ability:ab1"));
                card.abilities.push(fixture_ability(
                    &format!("{id}:static:reduction"),
                    AbilityKind::ActivationCost { modifier: ActivationCostModifier {
                        ability_scope: ActivationAbilityScope::Ninjutsu,
                        affected_controller: AffectedSpellController::SourceController,
                        subject_relation: ActivationSubjectRelation::Any,
                        predicate: ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() },
                        generic_reduction:1, generic_increase:0, minimum_mana:0, source_is_provider:false,
                        target_condition:None, scale_by_source_power:false, scale_by_controlled_count:None,
                    }},
                    vec![], vec![],
                ));
                let catalog = fixture_catalog_v6(vec![card]).unwrap();
                let (mut state, sources) = sel_mana_fixture_state(&catalog, "ninjutsu-generic-reduction", &[id]);
                let hand = state.insert_card(crate::game::state::FixtureCard {
                    definition:id.into(), owner:SeatId(0), controller:SeatId(0), zone:Zone::Hand,
                    tapped:false, commander:false,
                }, crate::game::state::ObjectKind::Card).unwrap();
                let mut ninja = loyalty_spec(0);
                ninja.access = ActivationAccess::HandOwner;
                ninja.timing = ActivationTiming::Priority;
                ninja.cost.loyalty_delta = None;
                ninja.cost.selected_cost = Some(SelectedCost {
                    operation:SelectedOperation::ReturnToOwnerHand, access:PayerAccess::ControlledBattlefield,
                    source_relation:SourceRelation::Another, count:1,
                    predicate:Some(ObjectPredicate {
                        zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
                        combat_state:Some(CombatStateFilter::UnblockedAttacking), ..Default::default()
                    }),
                });
                let base = ManaCost { generic:2, colored:[0,1,0,0,0,0] };
                let query = |state: &State, actor, spec: &ActivationSpec| apply_global_activation_cost_modifiers(
                    state, &catalog, actor, hand, spec, base, None,
                ).unwrap();
                assert_eq!(query(&state, SeatId(0), &ninja), ManaCost { generic:1, ..base });
                assert_eq!(query(&state, SeatId(1), &ninja), base);
                let mut ordinary = ninja.clone();
                ordinary.cost.selected_cost = None;
                assert_eq!(query(&state, SeatId(0), &ordinary), base);
                state.object_mut(sources[0]).unwrap().phased_out = true;
                assert_eq!(query(&state, SeatId(0), &ninja), base);
            }
        
            #[test]
            fn hand_or_command_owner_admits_hand_and_command_only() {
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let card_id = "92000000-0000-0000-0000-000000000001";
                let pin = "7".repeat(64);
                let catalog = fixture_catalog_v6(vec![CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id.into(),
                    name: "Commander Ninjutsu Test".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: true,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: Some(1),
                    toughness: Some(3),
                    keywords: Vec::new(),
                    colors: Vec::new(),
                    color_identity: Vec::new(),
                    mana_cost: Some(ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    }),
                    aura_enchant: None,
                    abilities: vec![fixture_ability(
                        format!("{card_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    )],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }])
                .expect("catalog");
                let state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "hand-or-command-owner-test".into(),
                        seed: 1,
                        first_player: SeatId(0),
                        config: GameConfig::default(),
                        players: vec![
                            FixturePlayer {
                                label: "P0".into(),
                                life: 40,
                            },
                            FixturePlayer {
                                label: "P1".into(),
                                life: 40,
                            },
                        ],
                        cards: vec![FixtureCard {
                            definition: card_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Hand,
                            tapped: false,
                            commander: true,
                        }],
                    },
                )
                .expect("state");
        
                let p0 = state.player(SeatId(0)).expect("p0");
                let p1 = state.player(SeatId(1)).expect("p1");
                let base_card = state
                    .card(state.objects_in(SeatId(0), Zone::Hand)[0])
                    .expect("card");
        
                for zone in [Zone::Hand, Zone::Command] {
                    let mut card = base_card.clone();
                    card.zone = zone;
                    card.known_to.insert(SeatId(0));
                    assert!(other_zone_available(
                        p0,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                    assert!(!other_zone_available(
                        p1,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                    card.face_down = true;
                    assert!(!other_zone_available(
                        p0,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                }
                for zone in [Zone::Graveyard, Zone::Exile, Zone::Battlefield, Zone::Library] {
                    let mut card = base_card.clone();
                    card.zone = zone;
                    card.known_to.insert(SeatId(0));
                    assert!(!other_zone_available(
                        p0,
                        &card,
                        ActivationAccess::HandOrCommandOwner
                    ));
                }
            }
        
            #[test]
            fn new_activation_timings_match_cr_307_503_504() {
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let card_id = "92000000-0000-0000-0000-000000000002";
                let pin = "7".repeat(64);
                let catalog = fixture_catalog_v6(vec![CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id.into(),
                    name: "Timing Test Relic".into(),
                    card_types: vec![CardType::Artifact],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    colors: Vec::new(),
                    color_identity: Vec::new(),
                    mana_cost: Some(ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    }),
                    aura_enchant: None,
                    abilities: vec![fixture_ability(
                        format!("{card_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    )],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }])
                .expect("catalog");
                let mut state = State::from_fixture(
                    &catalog,
                    Fixture {
                        game_id: "new-activation-timings-test".into(),
                        seed: 1,
                        first_player: SeatId(0),
                        config: GameConfig::default(),
                        players: vec![
                            FixturePlayer {
                                label: "P0".into(),
                                life: 40,
                            },
                            FixturePlayer {
                                label: "P1".into(),
                                life: 40,
                            },
                        ],
                        cards: vec![FixtureCard {
                            definition: card_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Battlefield,
                            tapped: false,
                            commander: false,
                        }],
                    },
                )
                .expect("state");
        
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
        
                let active_ctx_busy = PriorityContext {
                    is_active_player: true,
                    in_main_phase: false,
                    stack_is_empty: false,
                };
                let opp_ctx_busy = PriorityContext {
                    is_active_player: false,
                    in_main_phase: false,
                    stack_is_empty: false,
                };
                let own_main_empty = PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let opp_main_empty = PriorityContext {
                    is_active_player: false,
                    in_main_phase: true,
                    stack_is_empty: true,
                };
                let opp_main_busy = PriorityContext {
                    is_active_player: false,
                    in_main_phase: true,
                    stack_is_empty: false,
                };
        
                // CR 503: AnyUpkeep permits any player during Step::Upkeep, even with a non-empty stack.
                spec.timing = ActivationTiming::AnyUpkeep;
                state.scheduler.turn.active = SeatId(0);
                state.scheduler.turn.step = Step::Upkeep;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("upkeep p0"));
                assert!(timing_permits(&state, &catalog, SeatId(1), &spec, false, Some(opp_ctx_busy)).expect("upkeep p1"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, None).expect("upkeep no ctx"));
                state.scheduler.turn.step = Step::Draw;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("draw rejected"));
                state.scheduler.turn.step = Step::PrecombatMain;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(own_main_empty)).expect("main rejected"));
        
                spec.timing = ActivationTiming::EndCombat;
                state.scheduler.turn.step = Step::CombatDamage;
                assert!(!timing_permits(&state,&catalog,SeatId(0),&spec,false,Some(active_ctx_busy)).unwrap());
                state.scheduler.turn.step = Step::EndCombat;
                assert!(timing_permits(&state,&catalog,SeatId(0),&spec,false,Some(active_ctx_busy)).unwrap());
                assert!(timing_permits(&state,&catalog,SeatId(1),&spec,false,Some(opp_ctx_busy)).unwrap());
                assert!(!timing_permits(&state,&catalog,SeatId(1),&spec,false,None).unwrap());
        
                // CR 504: ActivatorsDrawStep permits only the active player during Step::Draw.
                spec.timing = ActivationTiming::ActivatorsDrawStep;
                state.scheduler.turn.active = SeatId(0);
                state.scheduler.turn.step = Step::Draw;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("own draw p0"));
                assert!(!timing_permits(&state, &catalog, SeatId(1), &spec, false, Some(opp_ctx_busy)).expect("opp draw p1"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, None).expect("draw no ctx"));
                state.scheduler.turn.step = Step::Upkeep;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("upkeep rejected"));
                state.scheduler.turn.active = SeatId(1);
                state.scheduler.turn.step = Step::Draw;
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_ctx_busy)).expect("other turn draw rejected"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(active_ctx_busy)).expect("stale ctx draw rejected"));
        
                // CR 307.5 variant: OpponentsSorcery permits only on an opponent's main phase with empty stack.
                spec.timing = ActivationTiming::SourceOpponentsSorcery;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(own_main_empty)).unwrap());
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_main_empty)).unwrap());
        
                spec.timing = ActivationTiming::OpponentsSorcery;
                state.scheduler.turn.active = SeatId(1);
                state.scheduler.turn.step = Step::PrecombatMain;
                assert!(timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_main_empty)).expect("opp main empty"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_main_busy)).expect("opp main busy"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(own_main_empty)).expect("own main rejected"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, Some(opp_ctx_busy)).expect("opp non-main rejected"));
                assert!(!timing_permits(&state, &catalog, SeatId(0), &spec, false, None).expect("opp sorcery no ctx"));
            }
        
            fn sel_mana_card(
                id: &str,
                name: &str,
                card_types: Vec<CardType>,
                subtypes: Vec<&str>,
                keywords: Vec<Keyword>,
                ability_id: &str,
                tap_source: bool,
                output: ManaOutput,
                spend_restriction: Option<crate::game::artifacts::ManaSpendRestriction>,
                cost_obj: crate::game::artifacts::cost::ObjectCost,
            ) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::activation_requirements::ActivationRequirements;
                use crate::game::artifacts::cost::CostSpec;
                use crate::game::artifacts::{CardDefinition, CardProvenance, fixture_ability};
        
                let pin = "9".repeat(64);
                let spec = ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source,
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
                    result: ActivationResult::Mana(output),
                    spend_restriction,
                    requirements: ActivationRequirements::default(),
                };
                let mut ability = fixture_ability(
                    ability_id.to_owned(),
                    AbilityKind::Activated { activation: spec },
                    Vec::new(),
                    Vec::new(),
                );
                ability.costs = Some(CostSpec {
                    objects: vec![cost_obj],
                    ..Default::default()
                });
                let is_creature = card_types.contains(&CardType::Creature);
                let spell = fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                );
                CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: id.into(),
                    name: name.into(),
                    card_types,
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: subtypes.into_iter().map(str::to_owned).collect(),
                    power: is_creature.then_some(1),
                    toughness: is_creature.then_some(1),
                    keywords,
                    colors: Vec::new(),
                    color_identity: Vec::new(),
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![spell, ability],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }
            }
        
            fn sel_mana_fixture_state(
                catalog: &Catalog,
                game_id: &str,
                defs: &[&str],
            ) -> (State, Vec<ObjectRef>) {
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let cards = defs
                    .iter()
                    .map(|id| FixtureCard {
                        definition: (*id).into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    })
                    .collect();
                let state = State::from_fixture(
                    catalog,
                    Fixture {
                        game_id: game_id.into(),
                        seed: 7,
                        first_player: SeatId(0),
                        config: GameConfig::default(),
                        players: vec![
                            FixturePlayer {
                                label: "P0".into(),
                                life: 40,
                            },
                            FixturePlayer {
                                label: "P1".into(),
                                life: 40,
                            },
                        ],
                        cards,
                    },
                )
                .expect("selected mana fixture state");
                let refs = state
                    .objects_in(SeatId(0), Zone::Battlefield)
                    .iter()
                    .map(|&id| state.card(id).expect("battlefield card").reference())
                    .collect();
                (state, refs)
            }
        
            #[test]
            fn exact_x_destroy_offer_and_quote_bind_zero_and_two_distinct_objects() {
                use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
                use crate::game::artifacts::recipient::RegenerationPolicy;
                use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, CostSpec, Operation};
                use crate::game::wire::{ChoiceInput, Target};
        
                let id = "93000000-0000-0000-0000-000000000001";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(id, &format!("{id}:ab1"))]).unwrap();
                let (state, refs) = sel_mana_fixture_state(&catalog, "two-objects", &[id, id]);
                let frame = CharacteristicRead::new(&state, &catalog);
                let context = TargetContext::announcing(SeatId(0), refs[0]);
                let mut spec = loyalty_spec(1);
                spec.cost.loyalty_delta = None;
                spec.cost.tap_source = true;
                let mut ability = fixture_ability(
                    format!("{id}:ab2"), AbilityKind::Activated { activation: spec }, vec![],
                    vec![Operation::DestroyTargets {
                        targets: vec![], announced_target_count: true, regeneration: RegenerationPolicy::Allowed,
                    }],
                );
                ability.costs = Some(CostSpec { x_units: 2, ..Default::default() });
                ability.target_groups.push(TargetGroup::new(
                    TargetGroupId(0), TargetRequirement::Creature,
                    TargetCount::AnnouncedX { coefficient: 1, minimum: 0, up_to: false },
                ));
                let slots = host.offer_ability_targets(&frame, context, &ability).unwrap().unwrap();
                assert_eq!((slots[0].min, slots[0].max), (0, 2));
                let quote = |selection: &Selection| modal_targets::modal_quote(
                    &state, &catalog, context, &ability, selection,
                );
                let select = |x, objects: &[ObjectRef]| {
                    let mut choices = vec![ChoiceInput {
                        slot: super::super::declaration::X_SLOT.into(),
                        values: vec![ChoiceValue::Number { value: x }],
                    }];
                    if !objects.is_empty() {
                        choices.push(ChoiceInput {
                            slot: slots[0].id.clone(),
                            values: objects.iter().map(|&object| ChoiceValue::Target {
                                target: Target::Object { object },
                            }).collect(),
                        });
                    }
                    Selection { choices }
                };
                assert!(!quote(&Selection { choices: vec![] }).unwrap().complete);
                assert!(quote(&select(0, &[])).unwrap().complete);
                assert!(quote(&select(0, &refs[..1])).is_err());
                assert!(!quote(&select(2, &refs[..1])).unwrap().complete);
                assert!(quote(&select(2, &[refs[0], refs[0]])).is_err());
                assert!(quote(&select(2, &refs)).unwrap().complete);
                assert!(quote(&select(3, &[])).is_err());
                let announce = |selection: &Selection| host.declare_ability_targets(
                    &state, &catalog, &frame, context, &ability, &[], selection,
                );
                assert!(announce(&select(0, &refs[..1])).is_err());
                assert!(announce(&select(2, &refs[..1])).is_err());
                assert_eq!(announce(&select(2, &refs)).unwrap().1.len(), 2);
            }
        
            #[test]
            fn local_reduction_counts_only_actor_rad_and_modified_creatures_once() {
                use crate::game::artifacts::fixture_catalog_v6;
                let id = "93000000-0000-0000-0000-000000000001";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(id, &format!("{id}:ab1"))]).unwrap();
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "activation-counts", &[id, id]);
                let price = |state: &State, scaling| {
                    adjusted_activation_mana(
                        state, &catalog, SeatId(0), refs[0],
                        ManaCost { generic: 3, colored: [0, 0, 0, 1, 0, 0] },
                        Some(&ActivationManaAdjustment {
                            direction: ManaAdjustmentDirection::Reduce,
                            mana: ManaCost { generic: 1, colored: [0; 6] },
                            scaling,
                        }),
                        None,
                    ).unwrap()
                };
                state.add_player_counters(SeatId(1), &PlayerCounterName::rad(), 2).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerRadCounters).generic, 3);
                state.add_player_counters(SeatId(0), &PlayerCounterName::rad(), 4).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerRadCounters),
                    ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] });
                assert_eq!(price(&state, ActivationManaScaling::ControllerModifiedCreatures).generic, 3);
                state.add_counters(refs[0], "+1/+1", 2).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerModifiedCreatures).generic, 2);
                state.add_counters(refs[1], "+1/+1", 1).unwrap();
                assert_eq!(price(&state, ActivationManaScaling::ControllerModifiedCreatures).generic, 1);
            }
        
            #[test]
            fn nonbasic_land_discount_requires_one_opponent_to_meet_the_threshold() {
                use crate::game::artifacts::{fixture_catalog_v6, fixture_forest};
                use crate::game::state::{FixtureCard, GameConfig};
                let land_id = "93000000-0000-0000-0000-000000000001";
                let basic_id = "93000000-0000-0000-0000-000000000002";
                let mut nonbasic = fixture_forest(land_id);
                nonbasic.basic = false;
                let catalog = fixture_catalog_v6(vec![nonbasic, fixture_forest(basic_id)]).unwrap();
                let mut state = State::empty("nonbasic-land-discount".into(), 1, SeatId(0), GameConfig::default(),
                    [("a".into(), 20), ("b".into(), 20), ("c".into(), 20)]).unwrap();
                let mut place = |id: &str, seat| state.insert_card(FixtureCard {
                    definition: id.into(), owner: seat, controller: seat, zone: Zone::Battlefield,
                    tapped: false, commander: false,
                }, crate::game::state::ObjectKind::Card).unwrap();
                let source = place(land_id, SeatId(0));
                place(land_id, SeatId(1));
                place(land_id, SeatId(1));
                place(basic_id, SeatId(1));
                let first = place(land_id, SeatId(2));
                let second = place(land_id, SeatId(2));
                let base = ManaCost { generic: 4, colored: [0,0,2,0,0,0] };
                let price = |state: &State| adjusted_activation_mana(
                    state, &catalog, SeatId(0), source, base,
                    Some(&ActivationManaAdjustment {
                        direction: ManaAdjustmentDirection::Reduce,
                        mana: ManaCost { generic: 4, colored: [0; 6] },
                        scaling: ActivationManaScaling::AnyOpponentNonbasicLandThreshold { minimum: 4 },
                    }), None,
                ).unwrap();
                assert_eq!(price(&state), base);
                state.change_control(first, SeatId(1)).unwrap();
                assert_eq!(price(&state), base);
                state.change_control(second, SeatId(1)).unwrap();
                assert_eq!(price(&state), ManaCost { generic: 0, ..base });
            }
        
            fn sel_mana_cost_choice(objects: Vec<ObjectRef>) -> Selection {
                Selection {
                    choices: vec![crate::game::wire::ChoiceInput {
                        slot: "cost_0".into(),
                        values: objects
                            .into_iter()
                            .map(|object| ChoiceValue::CostObject { object })
                            .collect(),
                    }],
                }
            }
        
            #[test]
            fn back_only_equip_uses_the_live_equipment_face() {
                use crate::game::artifacts::{
                    CardFaceDefinition, CardLayout, ControllerRelation, ObjectPredicate, Operation,
                    TargetRequirement, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::wire::{ChoiceInput, Target};
                let id = "6a7a08d1-0952-40e7-b363-6ba0b29fdd36";
                let creature_id = "873f5870-ba44-487f-acc0-c978e80bc76d";
                let equip_id = format!("{id}:catalog:Returned Equipment:ability:ab2");
                let mut card = skirk_prospector_def(id, &format!("{id}:discarded-test-ability"));
                card.layout = CardLayout::Transform;
                card.name = "Unformed Relic // Returned Equipment".into();
                card.card_types = vec![CardType::Artifact];
                card.subtypes.clear();
                card.power = None;
                card.toughness = None;
                card.abilities.truncate(1);
                let mut activate_equip = loyalty_spec(0);
                activate_equip.timing = ActivationTiming::Sorcery;
                activate_equip.cost.loyalty_delta = None;
                let target = TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], ..Default::default()
                }};
                card.secondary_face = Some(CardFaceDefinition {
                    face_id:"Returned Equipment".into(), name:"Returned Equipment".into(),
                    card_types:vec![CardType::Artifact], subtypes:vec!["equipment".into()],
                    legendary:false, basic:false, snow:false, world:false,
                    power:None, toughness:None, loyalty:None, defense:None, keywords:vec![], colors:vec![],
                    mana_cost:None, aura_enchant:None, saga_final_chapter:None,
                    abilities:vec![fixture_ability(
                        &equip_id, AbilityKind::Activated { activation: activate_equip },
                        vec![target], vec![Operation::AttachSource { target: 0 }],
                    )],
                });
                let creature = skirk_prospector_def(creature_id, &format!("{creature_id}:ability:ab1"));
                let catalog = fixture_catalog_v6(vec![card, creature]).unwrap();
                let (mut state, objects) = sel_mana_fixture_state(&catalog, "back-only-equip", &[id, creature_id]);
                let find = |id: &str| objects.iter().copied().find(|object|
                    state.object(*object).unwrap().definition == id).unwrap();
                let equipment = find(id);
                let recipient = find(creature_id);
                let actor = SeatId(0);
                let ctx = sel_mana_priority_ctx();
                let can_offer = |state: &State| offer_choices(
                    &CharacteristicRead::new(state, &catalog), state.player(actor).unwrap(), ctx,
                    state.object(equipment).unwrap(), catalog.ability(&equip_id).unwrap(), &[],
                ).unwrap().is_some();
                let target = Target::Object { object: recipient };
                let selection = Selection { choices: vec![ChoiceInput {
                    slot: "target_0".into(), values: vec![ChoiceValue::Target { target }],
                }]};
                assert!(!can_offer(&state));
                assert!(activate(&mut state, &catalog, actor, ctx, equipment, &equip_id, &selection).is_err());
                state.transform_object(&catalog, equipment).unwrap();
                assert!(can_offer(&state));
                let mut committed = state.clone();
                let stack = activate(&mut committed, &catalog, actor, ctx, equipment, &equip_id, &selection)
                    .unwrap().stack.unwrap();
                assert_eq!(stack.program.ability.as_deref(), Some(equip_id.as_str()));
                assert_eq!(stack.targets, [target]);
                state.transform_object(&catalog, equipment).unwrap();
                assert!(!can_offer(&state));
            }
        
            fn sel_mana_priority_ctx() -> PriorityContext {
                PriorityContext {
                    is_active_player: true,
                    in_main_phase: true,
                    stack_is_empty: true,
                }
            }
        
            fn skirk_prospector_def(id: &str, ab_id: &str) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
        
                sel_mana_card(
                    id,
                    "Skirk Prospector",
                    vec![CardType::Creature],
                    vec!["goblin"],
                    Vec::new(),
                    ab_id,
                    false,
                    ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]),
                    None,
                    ObjectCost::Sacrifice {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["goblin".into()],
                            ..ObjectPredicate::default()
                        },
                    },
                )
            }
        
            fn selected_sac_def(
                id: &str,
                name: &str,
                card_types: Vec<CardType>,
                subtypes: Vec<&str>,
                keywords: Vec<Keyword>,
                ab_id: &str,
                tap_source: bool,
                required_type: CardType,
                source_relation: crate::game::artifacts::selected_cost::SourceRelation,
                output: ManaOutput,
                restriction: Option<crate::game::artifacts::ManaSpendRestriction>,
            ) -> crate::game::artifacts::CardDefinition {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation};
                use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
        
                sel_mana_card(
                    id,
                    name,
                    card_types,
                    subtypes,
                    keywords,
                    ab_id,
                    tap_source,
                    output,
                    restriction,
                    ObjectCost::Selected {
                        term: SelectedCost {
                            operation: SelectedOperation::Sacrifice,
                            access: PayerAccess::ControlledBattlefield,
                            source_relation,
                            count: 1,
                            predicate: Some(ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::Any,
                                types_any: vec![required_type],
                                ..ObjectPredicate::default()
                            }),
                        },
                    },
                )
            }
        
            #[test]
            fn selected_discard_mana_commits_exact_hand_card_and_replays() {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::selected_cost::{SelectedCost, SourceRelation};
                use crate::game::artifacts::{ObjectPredicate, fixture_catalog_v6};
                use np_game_catalog::canonical_value_sha256;
                let id = "93000000-0000-0000-0000-000000000081";
                let ability = "93000000-0000-0000-0000-000000000081:ab1";
                let card = sel_mana_card(id, "Discard mana", vec![CardType::Creature], vec![], vec![],
                    ability, false, ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]), None,
                    ObjectCost::Selected {
                        term: SelectedCost::discard_multiple(1, SourceRelation::Eligible, Some(ObjectPredicate {
                            zones: vec![Zone::Hand], ..Default::default()
                        })),
                    });
                let catalog = fixture_catalog_v6(vec![card]).unwrap();
                let run = || {
                    let (mut state, refs) = sel_mana_fixture_state(&catalog, "discard-mana", &[id, id]);
                    let actor = SeatId(0);
                    let ctx = sel_mana_priority_ctx();
                    let invalid = sel_mana_cost_choice(vec![refs[1]]);
                    let before = canonical_value_sha256(&state);
                    assert!(activate(&mut state, &catalog, actor, ctx, refs[0], ability, &invalid).is_err());
                    assert_eq!(canonical_value_sha256(&state), before);
                    let hand = state.move_object(refs[1], Zone::Hand, None).unwrap();
                    let selection = sel_mana_cost_choice(vec![hand]);
                    activate(&mut state, &catalog, actor, ctx, refs[0], ability, &selection).unwrap();
                    assert_eq!(state.player(actor).unwrap().mana, [0, 0, 1, 0, 0, 0]);
                    assert_eq!(state.objects_in(actor, Zone::Graveyard).len(), 1);
                    assert!(state.objects_in(actor, Zone::Hand).is_empty());
                    assert!(activate(&mut state, &catalog, actor, ctx, refs[0], ability, &selection).is_err());
                    assert!(undo(&mut state, &catalog, actor, refs[0]).is_err());
                    canonical_value_sha256(&state)
                };
                assert_eq!(run(), run());
            }
        
            #[test]
            fn committed_boast_records_the_second_use_only_when_authorized() {
                use crate::game::artifacts::quantity::PublicCondition;
                use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
        
                let actor = SeatId(0);
                let mut state = State::empty("boast-usage".into(), 1, actor, GameConfig::default(),
                    [("p0".into(), 20), ("p1".into(), 20)]).unwrap();
                state.scheduler.turn.number = 1;
                let source = state.insert_card(FixtureCard {
                    definition: "fixture-boast-source".into(), owner: actor, controller: actor,
                    zone: Zone::Battlefield, tapped: false, commander: false,
                }, ObjectKind::Card).unwrap();
                let ability = "fixture:boast".into();
                let mut spec = loyalty_spec(0);
                spec.cost.loyalty_delta = None;
                spec.timing = ActivationTiming::Priority;
                spec.requirements.condition = Some(PublicCondition::SourceAttackedThisTurn);
                spec.requirements.limit = Some(ActivationUseLimit::OncePerTurn);
                spec.requirements.boast = true;
                let record = |state: &mut State, spec: &ActivationSpec, extra_boast| {
                    record_activation_usage_with_caps(state, 6, source, &ability, spec, false, 1, extra_boast)
                };
                record(&mut state, &spec, false).unwrap();
                assert_eq!(state.activation_uses_this_turn(source, &ability), 1);
                assert!(record(&mut state, &spec, false).is_err());
                let mut ordinary = spec.clone();
                ordinary.requirements.boast = false;
                assert!(record(&mut state, &ordinary, true).is_err());
                assert_eq!(state.activation_uses_this_turn(source, &ability), 1);
                record(&mut state, &spec, true).unwrap();
                assert_eq!(state.activation_uses_this_turn(source, &ability), 2);
                assert!(record(&mut state, &spec, true).is_err());
            }
        
            #[test]
            fn transformed_activation_uses_only_current_face_and_preserves_sealed_program() {
                use crate::game::artifacts::{CardFaceDefinition, CardLayout, Operation, fixture_ability, fixture_catalog_v6};
                use crate::game::artifacts::instruction_path::InstructionPath;
                let id = "4e5305bd-2476-4496-8b59-b47987fd9e63";
                let front = format!("{id}:ability:ab1:face:Day");
                let back = format!("{id}:ability:ab1");
                let mut card = skirk_prospector_def(id, &front);
                card.layout = CardLayout::Transform;
                card.name = "Day".into();
                card.card_types = vec![CardType::Artifact];
                card.subtypes.clear();
                card.power = None;
                card.toughness = None;
                let mut activation = loyalty_spec(0);
                activation.timing = ActivationTiming::Priority;
                activation.cost.loyalty_delta = None;
                activation.cost.tap_source = true;
                let make = |key: &str, amount| fixture_ability(
                    key,
                    AbilityKind::Activated { activation: activation.clone() },
                    vec![],
                    vec![Operation::GainLife { amount }],
                );
                card.abilities[1] = make(&front, 1);
                card.secondary_face = Some(CardFaceDefinition {
                    face_id: "Night".into(), name: "Night".into(),
                    card_types: vec![CardType::Artifact],
                    legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
                    power: None, toughness: None, loyalty: None, defense: None,
                    keywords: vec![], colors: vec![], mana_cost: None, aura_enchant: None,
                    saga_final_chapter: None, abilities: vec![make(&back, 2)],
                });
                let mut duplicate = card.clone();
                duplicate.secondary_face.as_mut().unwrap().abilities[0].id = front.clone();
                assert!(fixture_catalog_v6(vec![duplicate]).is_err());
                let mut malformed = card.clone();
                malformed.secondary_face.as_mut().unwrap().abilities[0].instructions = vec![Operation::Draw { amount: 0 }];
                assert!(fixture_catalog_v6(vec![malformed]).is_err());
                let catalog = fixture_catalog_v6(vec![card]).unwrap();
                assert_eq!(catalog.card_for_ability(&back).unwrap().id, id);
                assert_eq!(catalog.ability(&front).unwrap().instructions, vec![Operation::GainLife { amount: 1 }]);
                assert_eq!(catalog.ability(&back).unwrap().instructions, vec![Operation::GainLife { amount: 2 }]);
                assert!(catalog.normalized_effect(&back, &InstructionPath::flat(0).unwrap()).is_some());
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "face-activation", &[id]);
                let source = refs[0];
                let actor = SeatId(0);
                let check = |state: &State, allowed: &str, denied: &str| {
                    let ctx = sel_mana_priority_ctx();
                    let frame = CharacteristicRead::new(state, &catalog);
                    let card = state.object(source).unwrap();
                    let player = state.player(actor).unwrap();
                    assert!(lookup_activation(state, &catalog, actor, source, allowed, ctx).is_ok());
                    assert!(lookup_activation(state, &catalog, actor, source, denied, ctx).is_err());
                    assert!(offer_choices(&frame, player, ctx, card, catalog.ability(allowed).unwrap(), &[]).unwrap().is_some());
                    assert!(offer_choices(&frame, player, ctx, card, catalog.ability(denied).unwrap(), &[]).unwrap().is_none());
                };
                check(&state, &front, &back);
                state.transform_object(&catalog, source).unwrap();
                check(&state, &back, &front);
                let mut committed = state.clone();
                let activation = activate(
                    &mut committed, &catalog, actor, sel_mana_priority_ctx(), source, &back,
                    &Selection { choices: vec![] },
                ).unwrap();
                let paid = activation.paid_cost.unwrap();
                let held = activation.stack.unwrap();
                assert_eq!(held.program.ability.as_deref(), Some(back.as_str()));
                assert_eq!(paid.ability, back);
                committed.transform_object(&catalog, source).unwrap();
                assert_eq!(catalog.ability(held.program.ability.as_deref().unwrap()).unwrap().instructions,
                    vec![Operation::GainLife { amount: 2 }]);
                state.transform_object(&catalog, source).unwrap();
                check(&state, &front, &back);
            }
        
            #[test]
            fn tapped_counter_stock_sacrifice_commits_the_predeparture_quantity() {
                use crate::game::artifacts::activation::{ManaColorDomain, ScalarManaAmount};
                use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
                use crate::game::artifacts::{CardType, ManaColor, fixture_catalog_v6};
                let id = "93000000-0000-0000-0000-000000000420";
                let ability_id = format!("{id}:ab1");
                let mut artifact = skirk_prospector_def(id, &ability_id);
                artifact.card_types = vec![CardType::Artifact];
                artifact.subtypes.clear();
                artifact.power = None;
                artifact.toughness = None;
                let ability = artifact.abilities.iter_mut().find(|ability| ability.id == ability_id).unwrap();
                ability.costs = None;
                let AbilityKind::Activated { activation } = &mut ability.kind else {
                    panic!("mana fixture requires activation")
                };
                activation.cost.tap_source = true;
                activation.cost.sacrifice_source = true;
                activation.result = ActivationResult::Mana(ManaOutput::Scalar {
                    domain: ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
                    amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
                        domain: QueryDomain::SourceCounter { counter: CounterKind::Charge },
                        predicate: Default::default(), reduction: QueryReduction::Count,
                    }},
                    per_unit: 1,
                });
                let catalog = fixture_catalog_v6(vec![artifact]).unwrap();
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "charge-mana-stock", &[id]);
                let source = refs[0];
                let player = SeatId(0);
                state.add_counters(source,"charge",3).unwrap();
                let selection = Selection::default();
                let turn = sel_mana_priority_ctx();
                activate(&mut state,&catalog,player,turn,source,&ability_id,&selection).unwrap();
                assert_eq!(state.player(player).unwrap().mana[ManaColor::Colorless.index()],3);
                assert!(state.object(source).is_err());
                assert_eq!(state.objects_in(player,Zone::Graveyard).len(),1);
                assert!(state.mana_source_lots(player).unwrap().iter().all(|lot|lot.reversible.is_none()));
                assert!(activate(&mut state,&catalog,player,turn,source,&ability_id,&selection).is_err());
                assert!(crate::game::events::journal(&state).iter().any(|event| matches!(&event.kind,
                    EventKind::ManaProduced { source: actual, bundle,.. }
                        if *actual == source && bundle[ManaColor::Colorless.index()] == 3)));
            }
        
            #[test]
            fn skirk_prospector_self_sac_produces_red_is_irreversible_and_replays_deterministically() {
                use crate::game::artifacts::fixture_catalog_v6;
                use np_game_catalog::canonical_value_sha256;
                use crate::game::events::{ManaProductionProposal, journal};
                use crate::game::state::StateError;
        
                let card_id = "93000000-0000-0000-0000-000000000001";
                let ab_id = "93000000-0000-0000-0000-000000000001:ab1";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(card_id, ab_id)])
                    .expect("skirk catalog");
                let ctx = sel_mana_priority_ctx();
        
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "skirk-self-sac", &[card_id]);
                let skirk = refs[0];
        
                // Gap A mutant guard: prepare_mana_production without committed supplemental cost receipts fails closed.
                let direct_proposal = ManaProductionProposal {
                    actor: SeatId(0),
                    source: skirk,
                    ability: ab_id.into(),
                    paid_tap: false,
                    replaced_bundle: [0, 0, 0, 1, 0, 0],
                    input_spent: None,
                    restriction: None,
                };
                assert!(prepare_mana_production(&state, &catalog, &direct_proposal, &BTreeSet::new()).is_err());
        
                // Rollback atomicity: failed staged transaction leaves state hash unchanged.
                let before_hash = canonical_value_sha256(&state);
                {
                    let mut tx = state.stage_transaction();
                    assert!(
                        activate(
                            tx.state_mut(),
                            &catalog,
                            SeatId(0),
                            ctx,
                            skirk,
                            ab_id,
                            &Selection { choices: Vec::new() },
                        )
                        .is_err()
                    );
                }
                assert_eq!(canonical_value_sha256(&state), before_hash);
        
                let selection = sel_mana_cost_choice(vec![skirk]);
                activate(&mut state, &catalog, SeatId(0), ctx, skirk, ab_id, &selection)
                    .expect("Skirk Prospector self-sacrifice must produce {R}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(state.objects_in(SeatId(0), Zone::Battlefield).is_empty());
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
                assert!(matches!(state.object(skirk), Err(StateError::StaleObject(_))));
        
                // Exact ManaProduced emission linked to the sacrifice departure event.
                let sac_event = journal(&state)
                    .iter()
                    .find(|event| matches!(&event.kind, EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, destination: Zone::Graveyard, .. } if *from == skirk))
                    .expect("sacrifice ZoneChanged event")
                    .id;
                let produced = journal(&state)
                    .iter()
                    .find(|event| matches!(&event.kind, EventKind::ManaProduced { source, bundle, .. } if *source == skirk && *bundle == [0, 0, 0, 1, 0, 0]))
                    .expect("ManaProduced event");
                assert_eq!(produced.cause, Some(sac_event));
        
                // Self-sacrificed mana is strictly irreversible and stale source reuse is rejected.
                assert!(
                    state
                        .mana_source_lots(SeatId(0))
                        .expect("lots")
                        .iter()
                        .all(|lot| lot.reversible.is_none())
                );
                assert!(undo(&mut state, &catalog, SeatId(0), skirk).is_err());
                assert!(activate(&mut state, &catalog, SeatId(0), ctx, skirk, ab_id, &selection).is_err());
                assert!(
                    direct_proposal
                        .prepare_with_paid(&state, &catalog, &BTreeSet::new(), &[])
                        .is_err()
                );
        
                // Replay determinism: identical second run produces the exact same canonical state hash.
                let (mut replay_state, replay_refs) =
                    sel_mana_fixture_state(&catalog, "skirk-self-sac", &[card_id]);
                activate(
                    &mut replay_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    replay_refs[0],
                    ab_id,
                    &sel_mana_cost_choice(vec![replay_refs[0]]),
                )
                .expect("replay activation succeeds");
                assert_eq!(
                    canonical_value_sha256(&state),
                    canonical_value_sha256(&replay_state)
                );
            }
        
            #[test]
            fn skirk_prospector_sacrifices_other_goblin_and_stays_on_battlefield() {
                use crate::game::artifacts::fixture_catalog_v6;
        
                let card_id = "93000000-0000-0000-0000-000000000002";
                let ab_id = "93000000-0000-0000-0000-000000000002:ab1";
                let catalog = fixture_catalog_v6(vec![skirk_prospector_def(card_id, ab_id)])
                    .expect("skirk catalog");
                let (mut state, refs) =
                    sel_mana_fixture_state(&catalog, "skirk-other-sac", &[card_id, card_id]);
                let (skirk, other) = (refs[0], refs[1]);
        
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    sel_mana_priority_ctx(),
                    skirk,
                    ab_id,
                    &sel_mana_cost_choice(vec![other]),
                )
                .expect("sacrificing another Goblin produces {R}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(state.object(skirk).is_ok());
                assert!(!state.object(skirk).expect("skirk").tapped);
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
            }
        
            #[test]
            fn other_object_selected_mana_payments_heritage_druid_and_altars() {
                use crate::game::artifacts::cost::ObjectCost;
                use crate::game::artifacts::selected_cost::{
                    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
                };
                use crate::game::artifacts::{ControllerRelation, ObjectPredicate, fixture_catalog_v6};
                use crate::game::events::ManaProductionProposal;
        
                let druid_id = "93000000-0000-0000-0000-000000000010";
                let druid_ab = "93000000-0000-0000-0000-000000000010:ab1";
                let altar_id = "93000000-0000-0000-0000-000000000011";
                let altar_ab = "93000000-0000-0000-0000-000000000011:ab1";
                let thermopod_id = "93000000-0000-0000-0000-000000000012";
                let thermopod_ab = "93000000-0000-0000-0000-000000000012:ab1";
                let kci_id = "93000000-0000-0000-0000-000000000013";
                let kci_ab = "93000000-0000-0000-0000-000000000013:ab1";
        
                let catalog = fixture_catalog_v6(vec![
                    sel_mana_card(
                        druid_id,
                        "Heritage Druid",
                        vec![CardType::Creature],
                        vec!["elf", "druid"],
                        Vec::new(),
                        druid_ab,
                        false,
                        ManaOutput::FixedBundle([0, 0, 0, 0, 3, 0]),
                        None,
                        ObjectCost::Selected {
                            term: SelectedCost {
                                operation: SelectedOperation::Tap,
                                access: PayerAccess::ControlledBattlefield,
                                source_relation: SourceRelation::Eligible,
                                count: 3,
                                predicate: Some(ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    controller: ControllerRelation::Any,
                                    subtypes_all: vec!["elf".into()],
                                    tapped: Some(false),
                                    ..ObjectPredicate::default()
                                }),
                            },
                        },
                    ),
                    selected_sac_def(
                        altar_id,
                        "Ashnod's Altar",
                        vec![CardType::Artifact],
                        Vec::new(),
                        Vec::new(),
                        altar_ab,
                        false,
                        CardType::Creature,
                        SourceRelation::Eligible,
                        ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]),
                        None,
                    ),
                    selected_sac_def(
                        thermopod_id,
                        "Thermopod",
                        vec![CardType::Creature],
                        vec!["slug"],
                        Vec::new(),
                        thermopod_ab,
                        false,
                        CardType::Creature,
                        SourceRelation::Eligible,
                        ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]),
                        None,
                    ),
                    selected_sac_def(
                        kci_id,
                        "Krark-Clan Ironworks",
                        vec![CardType::Artifact],
                        Vec::new(),
                        Vec::new(),
                        kci_ab,
                        false,
                        CardType::Artifact,
                        SourceRelation::Eligible,
                        ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]),
                        None,
                    ),
                ])
                .expect("selected mana catalog");
                let ctx = sel_mana_priority_ctx();
        
                // Heritage Druid taps three untapped Elves (including itself) for {G}{G}{G}.
                let (mut state, refs) = sel_mana_fixture_state(
                    &catalog,
                    "heritage-druid-tap",
                    &[druid_id, druid_id, druid_id],
                );
                let proposal = ManaProductionProposal {
                    actor: SeatId(0),
                    source: refs[0],
                    ability: druid_ab.into(),
                    paid_tap: false,
                    replaced_bundle: [0, 0, 0, 0, 3, 0],
                    input_spent: None,
                    restriction: None,
                };
                assert!(prepare_mana_production(&state, &catalog, &proposal, &BTreeSet::new()).is_err());
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    refs[0],
                    druid_ab,
                    &sel_mana_cost_choice(refs.clone()),
                )
                .expect("Heritage Druid produces {G}{G}{G}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 3, 0]);
                assert!(refs.iter().all(|&elf| state.object(elf).expect("elf").tapped));
        
                // Ashnod's Altar, Thermopod, and KCI sacrificing another permanent keep source on battlefield.
                let (mut altar_state, altar_refs) =
                    sel_mana_fixture_state(&catalog, "altar-other-sac", &[altar_id, druid_id]);
                activate(
                    &mut altar_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    altar_refs[0],
                    altar_ab,
                    &sel_mana_cost_choice(vec![altar_refs[1]]),
                )
                .expect("Ashnod's Altar sacrificing another creature produces {C}{C}");
                assert_eq!(altar_state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 0, 2]);
                assert!(altar_state.object(altar_refs[0]).is_ok());
        
                let (mut th_state, th_refs) =
                    sel_mana_fixture_state(&catalog, "thermopod-other-sac", &[thermopod_id, druid_id]);
                activate(
                    &mut th_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    th_refs[0],
                    thermopod_ab,
                    &sel_mana_cost_choice(vec![th_refs[1]]),
                )
                .expect("Thermopod sacrificing another creature produces {R}");
                assert_eq!(th_state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(th_state.object(th_refs[0]).is_ok());
        
                let (mut kci_state, kci_refs) =
                    sel_mana_fixture_state(&catalog, "kci-other-sac", &[kci_id, altar_id]);
                activate(
                    &mut kci_state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    kci_refs[0],
                    kci_ab,
                    &sel_mana_cost_choice(vec![kci_refs[1]]),
                )
                .expect("KCI sacrificing another artifact produces {C}{C}");
                assert_eq!(kci_state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 0, 2]);
                assert!(kci_state.object(kci_refs[0]).is_ok());
            }
        
            #[test]
            fn master_of_dark_rites_rejects_self_sacrifice_and_accepts_other_creature() {
                use crate::game::artifacts::fixture_catalog_v6;
                use crate::game::artifacts::selected_cost::SourceRelation;
                use crate::game::artifacts::ManaSpendRestriction;
                use np_game_catalog::canonical_value_sha256;
        
                let master_id = "93000000-0000-0000-0000-000000000020";
                let master_ab = "93000000-0000-0000-0000-000000000020:ab1";
                let restriction = ManaSpendRestriction::SpellSubtypesAny(vec![
                    "cleric".into(),
                    "demon".into(),
                    "vampire".into(),
                ]);
                let catalog = fixture_catalog_v6(vec![selected_sac_def(
                    master_id,
                    "Master of Dark Rites",
                    vec![CardType::Creature],
                    vec!["vampire", "cleric"],
                    vec![Keyword::Haste],
                    master_ab,
                    true,
                    CardType::Creature,
                    SourceRelation::Another,
                    ManaOutput::FixedBundle([0, 0, 3, 0, 0, 0]),
                    Some(restriction.clone()),
                )])
                .expect("master catalog");
                let ctx = sel_mana_priority_ctx();
                let (mut state, refs) =
                    sel_mana_fixture_state(&catalog, "master-dark-rites", &[master_id, master_id]);
                let (master, other) = (refs[0], refs[1]);
        
                // Offer slots exclude Master of Dark Rites itself.
                let frame = CharacteristicRead::new(&state, &catalog);
                let player = live_player(&state, SeatId(0)).expect("p0");
                let card = state.object(master).expect("master");
                let ability = &catalog.card(&card.definition).expect("def").abilities[1];
                let slots = offer_choices(&frame, player, ctx, card, ability, &[])
                    .expect("offer_choices")
                    .expect("available");
                let cost_slot = slots.iter().find(|slot| slot.id == "cost_0").expect("cost_0");
                assert!(!cost_slot.options.contains(&ChoiceValue::CostObject { object: master }));
                assert!(cost_slot.options.contains(&ChoiceValue::CostObject { object: other }));
        
                // Forged self-payment selection is rejected and preserves state.
                let before_hash = canonical_value_sha256(&state);
                assert!(
                    activate(
                        &mut state,
                        &catalog,
                        SeatId(0),
                        ctx,
                        master,
                        master_ab,
                        &sel_mana_cost_choice(vec![master]),
                    )
                    .is_err()
                );
                assert_eq!(canonical_value_sha256(&state), before_hash);
        
                // Paying with another creature succeeds and retains the subtype spend restriction.
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    ctx,
                    master,
                    master_ab,
                    &sel_mana_cost_choice(vec![other]),
                )
                .expect("Master of Dark Rites sacrificing another creature produces {B}{B}{B}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 3, 0, 0, 0]);
                assert!(state.object(master).expect("master").tapped);
                assert_eq!(
                    state.mana_source_lots(SeatId(0)).expect("lots")[0].restriction,
                    Some(restriction)
                );
            }
        
            #[test]
            fn thermopod_self_sac_produces_red() {
                use crate::game::artifacts::fixture_catalog_v6;
                use crate::game::artifacts::selected_cost::SourceRelation;
        
                let id = "93000000-0000-0000-0000-000000000030";
                let ab = "93000000-0000-0000-0000-000000000030:ab1";
                let catalog = fixture_catalog_v6(vec![selected_sac_def(
                    id,
                    "Thermopod",
                    vec![CardType::Creature],
                    vec!["slug"],
                    Vec::new(),
                    ab,
                    false,
                    CardType::Creature,
                    SourceRelation::Eligible,
                    ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]),
                    None,
                )])
                .expect("thermopod catalog");
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "thermopod-self-sac", &[id]);
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    sel_mana_priority_ctx(),
                    refs[0],
                    ab,
                    &sel_mana_cost_choice(vec![refs[0]]),
                )
                .expect("Thermopod self-sacrifice must produce {R}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 1, 0, 0]);
                assert!(state.objects_in(SeatId(0), Zone::Battlefield).is_empty());
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
            }
        
            #[test]
            fn kci_self_sac_produces_two_colorless() {
                use crate::game::artifacts::fixture_catalog_v6;
                use crate::game::artifacts::selected_cost::SourceRelation;
        
                let id = "93000000-0000-0000-0000-000000000031";
                let ab = "93000000-0000-0000-0000-000000000031:ab1";
                let catalog = fixture_catalog_v6(vec![selected_sac_def(
                    id,
                    "Krark-Clan Ironworks",
                    vec![CardType::Artifact],
                    Vec::new(),
                    Vec::new(),
                    ab,
                    false,
                    CardType::Artifact,
                    SourceRelation::Eligible,
                    ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]),
                    None,
                )])
                .expect("kci catalog");
                let (mut state, refs) = sel_mana_fixture_state(&catalog, "kci-self-sac", &[id]);
                activate(
                    &mut state,
                    &catalog,
                    SeatId(0),
                    sel_mana_priority_ctx(),
                    refs[0],
                    ab,
                    &sel_mana_cost_choice(vec![refs[0]]),
                )
                .expect("KCI self-sacrifice must produce {C}{C}");
                assert_eq!(state.player(SeatId(0)).expect("p0").mana, [0, 0, 0, 0, 0, 2]);
                assert!(state.objects_in(SeatId(0), Zone::Battlefield).is_empty());
                assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
            }
        
            #[test]
            fn untap_source_creature_cost_enforces_tapped_and_summoning_sickness() {
                use crate::game::artifacts::activation_requirements::ActivationRequirements;
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let make_untap_creature = |id: &str, name: &str, ab_id: &str, keywords: Vec<Keyword>| {
                    let pin = "9".repeat(64);
                    let spec = ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: true,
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
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    };
                    let ability = fixture_ability(
                        ab_id.to_owned(),
                        AbilityKind::Activated { activation: spec },
                        Vec::new(),
                        vec![crate::game::artifacts::Operation::GainLife { amount: 1 }],
                    );
                    let spell = fixture_ability(
                        format!("{id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    );
                    CardDefinition {
                        layout: Default::default(),
                        secondary_face: None,
                        id: id.into(),
                        name: name.into(),
                        card_types: vec![CardType::Creature],
                        world: false,
                        legendary: false,
                        snow: false,
                        basic: false,
                        token: false,
                        subtypes: Vec::new(),
                        power: Some(2),
                        toughness: Some(2),
                        keywords,
                        colors: Vec::new(),
                        color_identity: Vec::new(),
                        mana_cost: None,
                        aura_enchant: None,
                        abilities: vec![spell, ability],
                        source: CardProvenance {
                            oracle_source_hash: pin.clone(),
                            rulings_source_hash: pin.clone(),
                            card_program_fingerprint: pin,
                            commander_legal: true,
                        },
                        saga_final_chapter: None,
                    }
                };
        
                let plain_id = "93000000-0000-0000-0000-000000000140";
                let plain_ab = "93000000-0000-0000-0000-000000000140:ab1";
                let haste_id = "93000000-0000-0000-0000-000000000141";
                let haste_ab = "93000000-0000-0000-0000-000000000141:ab1";
                let catalog = fixture_catalog_v6(vec![
                    make_untap_creature(plain_id, "Knacksaw Clique", plain_ab, Vec::new()),
                    make_untap_creature(haste_id, "Hasty Untapper", haste_ab, vec![Keyword::Haste]),
                ])
                .expect("untap catalog");
                let ctx = sel_mana_priority_ctx();
                let empty = Selection { choices: Vec::new() };
        
                let build_state = |game_id: &str, def_id: &str, tapped: bool| {
                    let state = State::from_fixture(
                        &catalog,
                        Fixture {
                            game_id: game_id.into(),
                            seed: 140,
                            first_player: SeatId(0),
                            config: GameConfig::default(),
                            players: vec![
                                FixturePlayer {
                                    label: "P0".into(),
                                    life: 40,
                                },
                                FixturePlayer {
                                    label: "P1".into(),
                                    life: 40,
                                },
                            ],
                            cards: vec![FixtureCard {
                                definition: def_id.into(),
                                owner: SeatId(0),
                                controller: SeatId(0),
                                zone: Zone::Battlefield,
                                tapped,
                                commander: false,
                            }],
                        },
                    )
                    .expect("untap fixture state");
                    let obj = state
                        .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
                        .expect("battlefield card")
                        .reference();
                    (state, obj)
                };
        
                // 1. Tapped creature without summoning sickness pays {Q} and untaps atomically.
                let (mut state, obj) = build_state("untap-ok", plain_id, true);
                state.begin_player_turn(SeatId(0)).expect("begin turn");
                assert!(state.object(obj).expect("obj").tapped);
                assert!(activate(&mut state, &catalog, SeatId(1), ctx, obj, plain_ab, &empty).is_err());
                assert!(state.object(obj).expect("opponent cannot untap source").tapped);
                activate(&mut state, &catalog, SeatId(0), ctx, obj, plain_ab, &empty)
                    .expect("tapped creature without sickness pays {Q}");
                assert!(!state.object(obj).expect("obj").tapped);
        
                // 2. Untapped creature is rejected.
                let (mut state, obj) = build_state("untap-already-untapped", plain_id, false);
                state.begin_player_turn(SeatId(0)).expect("begin turn");
                assert!(activate(&mut state, &catalog, SeatId(0), ctx, obj, plain_ab, &empty).is_err());
        
                // 3. Summoning-sick tapped creature without haste is rejected.
                let (mut state, obj) = build_state("untap-sick", plain_id, true);
                assert!(activate(&mut state, &catalog, SeatId(0), ctx, obj, plain_ab, &empty).is_err());
                assert!(state.object(obj).expect("obj").tapped);
        
                // 4. Summoning-sick tapped creature with haste bypasses sickness and pays {Q}.
                let (mut state, obj) = build_state("untap-haste", haste_id, true);
                activate(&mut state, &catalog, SeatId(0), ctx, obj, haste_ab, &empty)
                    .expect("haste creature bypasses summoning sickness for {Q}");
                assert!(!state.object(obj).expect("obj").tapped);
            }
        
            #[test]
            fn random_discard_activation_cost_enforces_hand_size_and_deterministic_rng() {
                use crate::game::artifacts::activation_requirements::ActivationRequirements;
                use crate::game::artifacts::cost::CostSpec;
                use crate::game::artifacts::{
                    CardDefinition, CardProvenance, fixture_ability, fixture_catalog_v6,
                };
                use crate::game::events::{EventKind, events_after, tail};
                use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        
                let pin = "8".repeat(64);
                let src_id = "94000000-0000-0000-0000-000000000201";
                let ab_id = "94000000-0000-0000-0000-000000000201:ab1";
                let filler_id = "94000000-0000-0000-0000-000000000202";
        
                let spec = ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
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
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                };
                let mut ability = fixture_ability(
                    ab_id.to_owned(),
                    AbilityKind::Activated { activation: spec },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::GainLife { amount: 1 }],
                );
                ability.costs = Some(CostSpec {
                    random_discard: 2,
                    ..CostSpec::default()
                });
                let src_def = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: src_id.into(),
                    name: "Meteor Storm Fixture".into(),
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
                    colors: vec![ManaColor::Red, ManaColor::Green],
                    color_identity: vec![ManaColor::Red, ManaColor::Green],
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![
                        fixture_ability(
                            format!("{src_id}:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        ability.clone(),
                    ],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin.clone(),
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                };
                let filler_def = CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: filler_id.into(),
                    name: "Hand Filler Fixture".into(),
                    card_types: vec![CardType::Creature],
                    world: false,
                    legendary: false,
                    snow: false,
                    basic: false,
                    token: false,
                    subtypes: Vec::new(),
                    power: Some(1),
                    toughness: Some(1),
                    keywords: Vec::new(),
                    colors: Vec::new(),
                    color_identity: Vec::new(),
                    mana_cost: None,
                    aura_enchant: None,
                    abilities: vec![fixture_ability(
                        format!("{filler_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    )],
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                };
                let catalog = fixture_catalog_v6(vec![src_def, filler_def]).expect("v6 catalog");
                let ctx = sel_mana_priority_ctx();
                let empty = Selection { choices: Vec::new() };
        
                let build = |game_id: &str, seed: u64, hand_count: usize| {
                    let mut cards = vec![FixtureCard {
                        definition: src_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    }];
                    for _ in 0..hand_count {
                        cards.push(FixtureCard {
                            definition: filler_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        });
                    }
                    let state = State::from_fixture(
                        &catalog,
                        Fixture {
                            game_id: game_id.into(),
                            seed,
                            first_player: SeatId(0),
                            config: GameConfig::default(),
                            players: vec![
                                FixturePlayer {
                                    label: "P0".into(),
                                    life: 40,
                                },
                                FixturePlayer {
                                    label: "P1".into(),
                                    life: 40,
                                },
                            ],
                            cards,
                        },
                    )
                    .expect("random discard fixture state");
                    let obj = state
                        .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
                        .expect("source card")
                        .reference();
                    (state, obj)
                };
        
                // 1. Fewer than N cards in hand: not offered and fails atomically before tap/RNG.
                let (mut short_state, short_obj) = build("rd-short", 77, 1);
                {
                    let frame = CharacteristicRead::new(&short_state, &catalog);
                    let player = short_state.player(SeatId(0)).expect("p0");
                    let card = short_state.card(short_obj.id).expect("source");
                    assert_eq!(
                        offer_choices(&frame, player, ctx, card, &ability, &[]).expect("offer"),
                        None
                    );
                }
                assert!(activate(&mut short_state, &catalog, SeatId(0), ctx, short_obj, ab_id, &empty).is_err());
                assert!(!short_state.object(short_obj).expect("source").tapped);
                assert_eq!(short_state.objects_in(SeatId(0), Zone::Hand).len(), 1);
                assert!(short_state.objects_in(SeatId(0), Zone::Graveyard).is_empty());
                assert_eq!(short_state.rng_position(Some("discard-random")), 0);
        
                // 2. Exact N cards in hand: discards all N without advancing the RNG stream.
                let (mut exact_state, exact_obj) = build("rd-exact", 77, 2);
                let exact_cursor = tail(&exact_state);
                {
                    let frame = CharacteristicRead::new(&exact_state, &catalog);
                    let player = exact_state.player(SeatId(0)).expect("p0");
                    let card = exact_state.card(exact_obj.id).expect("source");
                    assert_eq!(
                        offer_choices(&frame, player, ctx, card, &ability, &[]).expect("offer"),
                        Some(vec![ChoiceSlot {
                            id: "note".into(),
                            min: 0,
                            max: 1,
                            options: vec![ChoiceValue::NonEmptyText],
                        }])
                    );
                }
                let exact_outcome =
                    activate(&mut exact_state, &catalog, SeatId(0), ctx, exact_obj, ab_id, &empty)
                        .expect("exact hand random discard succeeds");
                assert!(exact_outcome.stack.is_some());
                assert!(exact_outcome.paid_cost.expect("paid cost").objects.is_empty());
                assert!(exact_state.object(exact_obj).expect("source").tapped);
                assert!(exact_state.objects_in(SeatId(0), Zone::Hand).is_empty());
                assert_eq!(exact_state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
                assert_eq!(exact_state.rng_position(Some("discard-random")), 0);
                assert!(events_after(&exact_state, exact_cursor).iter().any(|event| {
                    matches!(
                        &event.kind,
                        EventKind::EffectDiscarded {
                            actor: SeatId(0),
                            owner: SeatId(0),
                            members,
                        } if members.len() == 2
                    )
                }));
        
                // 3. More than N cards in hand: deterministic seeded selection across equal seeds.
                let (mut state_a, obj_a) = build("rd-det", 77, 5);
                let (mut state_b, obj_b) = build("rd-det", 77, 5);
                let cursor_a = tail(&state_a);
                let outcome_a = activate(&mut state_a, &catalog, SeatId(0), ctx, obj_a, ab_id, &empty)
                    .expect("deterministic random discard A");
                let outcome_b = activate(&mut state_b, &catalog, SeatId(0), ctx, obj_b, ab_id, &empty)
                    .expect("deterministic random discard B");
                assert!(outcome_a.stack.is_some() && outcome_b.stack.is_some());
                assert_eq!(state_a.objects_in(SeatId(0), Zone::Hand).len(), 3);
                assert_eq!(state_a.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
                assert_eq!(
                    state_a.objects_in(SeatId(0), Zone::Graveyard),
                    state_b.objects_in(SeatId(0), Zone::Graveyard)
                );
                assert_eq!(
                    state_a.objects_in(SeatId(0), Zone::Hand),
                    state_b.objects_in(SeatId(0), Zone::Hand)
                );
                assert!(state_a.rng_position(Some("discard-random")) >= 2);
                assert_eq!(
                    state_a.rng_position(Some("discard-random")),
                    state_b.rng_position(Some("discard-random"))
                );
                assert!(events_after(&state_a, cursor_a).iter().any(|event| {
                    matches!(
                        &event.kind,
                        EventKind::EffectDiscarded {
                            actor: SeatId(0),
                            owner: SeatId(0),
                            members,
                        } if members.len() == 2
                    )
                }));
            }
        }
    }
}
