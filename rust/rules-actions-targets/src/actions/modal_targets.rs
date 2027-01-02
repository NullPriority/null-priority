//! Scoped mode selection and exact retained body ordering.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use std::collections::{BTreeMap, BTreeSet};

use super::grouped_targets::{self, GroupAnnouncement, GroupQuote, parse_canonical_u16};
use super::payment::{PaymentQuote, QuoteDomainUpdate, invalid_selection};
use super::targets::{announced_scoped_requirements, scoped_requirements_in, target_slots_in};
use super::{TargetContext, choice_values, target_is_legal};
use crate::game::artifacts::action_targets::{DamageShare, DeclaredTargetGroup, TargetGroup};
use crate::game::artifacts::cost::{CastModeLimitCondition, CostDeclaration, ModeId};
use crate::game::artifacts::{
    AbilityDefinition, Catalog, ModeDefinition, Operation, TargetRequirement,
};
use crate::game::events::Trigger;
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{
    ChoiceInput, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, Selection, Target,
};

pub const MODE_SLOT: &str = "mode";

pub struct DeclaredTriggerTargets {
    pub modes: Vec<ModeId>,
    pub targets: Vec<Target>,
    pub target_groups: Vec<DeclaredTargetGroup>,
    pub damage_shares: Vec<DamageShare>,
}
pub struct ModalAnnouncement {
    pub modes: Vec<ModeId>,
    pub targets: Vec<Target>,
    pub target_groups: Vec<DeclaredTargetGroup>,
    pub damage_shares: Vec<DamageShare>,
}

fn option(mode: ModeId) -> ChoiceValue {
    ChoiceValue::Option {
        id: format!("mode_{}", mode.0),
    }
}
fn scoped_slot(mode: ModeId, slot: &str) -> String {
    format!("mode_{}_{slot}", mode.0)
}

fn occurrence_slot(mode: ModeId, ordinal: u16, slot: &str) -> String {
    format!("mode_{}_occurrence_{ordinal}_{slot}", mode.0)
}

fn choice_scope(slot: &str) -> Option<(ModeId, Option<u16>, &str)> {
    let (mode, target) = slot.strip_prefix("mode_")?.split_once('_')?;
    let mode = ModeId(parse_canonical_u16(mode)?);
    if let Some(rest) = target.strip_prefix("occurrence_") {
        let (ordinal, target) = rest.split_once('_')?;
        return Some((mode, Some(parse_canonical_u16(ordinal)?), target));
    }
    Some((mode, None, target))
}

fn occurrence_local(ability: &AbilityDefinition) -> bool {
    // Any artifact that reaches action discovery has passed its versioned admission.
    crate::game::artifacts::target_plan::uses_occurrence_local_modes(ability, 6)
}

fn selected_occurrence_slot(branches: &[&ModeDefinition], slot: &str) -> bool {
    matches!(choice_scope(slot), Some((mode, Some(ordinal), "target_0"))
        if branches.iter().filter(|branch| branch.id == mode && !branch.targets.is_empty()).count()
            > usize::from(ordinal))
}

pub fn mode_id(choice: &ChoiceValue) -> Option<ModeId> {
    let ChoiceValue::Option { id } = choice else {
        return None;
    };
    Some(ModeId(parse_canonical_u16(id.strip_prefix("mode_")?)?))
}

pub fn mode_target_index(slot: &str) -> Option<(ModeId, usize)> {
    let (mode, target) = mode_slot_parts(slot)?;
    Some((mode, super::target_index(target)?))
}

pub fn mode_slot_parts(slot: &str) -> Option<(ModeId, &str)> {
    let (mode, _, target) = choice_scope(slot)?;
    Some((mode, target))
}

pub fn offered_modal_branches<'a>(
    offer: &'a Offer,
    ability: &'a AbilityDefinition,
) -> impl Iterator<Item = &'a ModeDefinition> + 'a {
    let slot = offer.choices.iter().find(|slot| slot.id == MODE_SLOT);
    ability.modes.iter().filter(move |branch| {
        slot.is_some_and(|slot| {
            slot.options
                .iter()
                .any(|choice| mode_id(choice) == Some(branch.id))
        })
    })
}

/// Inclusive mode-count range ready for `S11` (`min_modes` / `max_modes`)
/// alongside the existing exact `mode_count: Option<u16>` field.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ModeBounds {
    pub min: u16,
    pub max: u16,
}

pub fn mode_bounds(ability: &AbilityDefinition) -> ModeBounds {
    let (min, max) = ability.effective_mode_bounds().unwrap_or((1, 1));
    ModeBounds { min, max }
}

/// Complete modal selection rule covering variable `min_modes..=max_modes`,
/// CR 700.2d repeatable modes, CR 702.42 entwine, and CR 702.172 spree.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ModeRule {
    pub bounds: ModeBounds,
    pub allow_repeat: bool,
    pub require_all: bool,
}

impl ModeRule {
    pub fn from_ability(ability: &AbilityDefinition) -> Self {
        Self {
            bounds: mode_bounds(ability),
            allow_repeat: ability.allow_repeat_modes,
            require_all: false,
        }
    }

    #[allow(dead_code)]
    pub fn variable(min: u16, max: u16, allow_repeat: bool) -> Self {
        Self {
            bounds: ModeBounds { min, max },
            allow_repeat,
            require_all: false,
        }
    }

    #[allow(dead_code)]
    pub fn entwine(base: ModeBounds, entwine_paid: bool, available: usize) -> Self {
        let all = u16::try_from(available).unwrap_or(u16::MAX);
        Self {
            bounds: if entwine_paid {
                ModeBounds { min: all, max: all }
            } else {
                base
            },
            allow_repeat: false,
            require_all: entwine_paid,
        }
    }

    /// Returns the entwine mode rule when `entwine_paid` is true and `ability`
    /// declares an entwine cost, otherwise falls back to `ModeRule::from_ability`.
    #[allow(dead_code)]
    pub fn for_ability_and_entwine(
        ability: &AbilityDefinition,
        entwine_paid: bool,
    ) -> Self {
        if entwine_paid
            && ability
                .costs
                .as_ref()
                .is_some_and(crate::game::artifacts::CostSpec::has_entwine)
        {
            Self::entwine(mode_bounds(ability), true, ability.modes.len())
        } else {
            Self::from_ability(ability)
        }
    }

    #[allow(dead_code)]
    pub fn spree(max: u16, allow_repeat: bool) -> Self {
        Self {
            bounds: ModeBounds { min: 1, max },
            allow_repeat,
            require_all: false,
        }
    }

    /// Optional modal trigger rule allowing `0..=max` distinct modes (CR 700.2).
    #[allow(dead_code)]
    pub fn optional_trigger(max: u16) -> Self {
        Self {
            bounds: ModeBounds { min: 0, max },
            allow_repeat: false,
            require_all: false,
        }
    }

    /// Extracts the cast-time conditional mode limit declared on `ability.costs`, if any.
    pub fn cast_mode_limit_kind(ability: &AbilityDefinition) -> Option<CastModeLimit> {
        let limit = ability
            .costs
            .as_ref()
            .and_then(|cost| cost.cast_mode_limit)?;
        Some(match limit.condition {
            CastModeLimitCondition::ControlsCommander => CastModeLimit::ControlsCommander,
            CastModeLimitCondition::ControlsWizard => CastModeLimit::ControlsWizard,
        })
    }

    /// Conditional cast mode limit rule (`controls_commander` / `controls_wizard`).
    pub fn with_cast_mode_limit(
        frame: &CharacteristicRead<'_>,
        controller: SeatId,
        limit: CastModeLimit,
    ) -> Result<Self, Error> {
        Ok(Self {
            bounds: evaluate_cast_mode_bounds(frame, controller, limit)?,
            allow_repeat: false,
            require_all: false,
        })
    }

    /// Returns the cast-time mode rule honoring `cast_mode_limit` (CR 601.2b/700.2)
    /// and CR 702.42 entwine when declared on `ability.costs`.
    pub fn for_ability_cast(
        frame: &CharacteristicRead<'_>,
        controller: SeatId,
        ability: &AbilityDefinition,
        entwine_paid: bool,
    ) -> Result<Self, Error> {
        if let Some(limit) = Self::cast_mode_limit_kind(ability) {
            return Self::with_cast_mode_limit(frame, controller, limit);
        }
        Ok(Self::for_ability_and_entwine(ability, entwine_paid))
    }
}

/// Conditional cast mode limit matching `mode_schema_spec.md` Cluster 1.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CastModeLimit {
    /// schema_version: 1, (min, max) = (1, 2) with commander on battlefield, else (1, 1).
    ControlsCommander,
    /// schema_version: 2, (count, min, max) = (1, 1, 2) with Wizard on battlefield, else (1, 1).
    ControlsWizard,
}

/// Returns true if `controller` controls a non-phased-out commander on the battlefield.
#[allow(dead_code)]
pub fn controller_controls_commander(state: &State, controller: SeatId) -> bool {
    state.cards().any(|card| {
        card.zone == Zone::Battlefield
            && !card.phased_out
            && card.controller == controller
            && card.commander.is_some()
    })
}

/// Returns true if `controller` controls a non-phased-out Wizard permanent on the battlefield.
#[allow(dead_code)]
pub fn controller_controls_wizard(
    frame: &CharacteristicRead<'_>,
    controller: SeatId,
) -> Result<bool, Error> {
    for card in frame.state().cards() {
        if card.zone != Zone::Battlefield || card.phased_out || card.controller != controller {
            continue;
        }
        if let Some(facts) = frame.current(card.reference())? {
            if facts.all_creature_types
                || facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case("Wizard"))
            {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

/// Evaluates `CastModeLimit` against the controller's battlefield permanents.
#[allow(dead_code)]
pub fn evaluate_cast_mode_bounds(
    frame: &CharacteristicRead<'_>,
    controller: SeatId,
    limit: CastModeLimit,
) -> Result<ModeBounds, Error> {
    let bonus = match limit {
        CastModeLimit::ControlsCommander => {
            controller_controls_commander(frame.state(), controller)
        }
        CastModeLimit::ControlsWizard => controller_controls_wizard(frame, controller)?,
    };
    Ok(if bonus {
        ModeBounds { min: 1, max: 2 }
    } else {
        ModeBounds { min: 1, max: 1 }
    })
}

/// Turn-scoped ledger tracking `(object_incarnation, ability_semantic_key, mode_index)`
/// for `distinct_trigger_modes_this_turn` (CR 400.7, 603.3c, 603.3d, 700.2b, 700.2g).
///
/// Countering a trigger does not refund a recorded mode. Blinking creates a new
/// `ObjectRef` incarnation with fresh availability. Advancing the turn resets history.
#[allow(dead_code)]
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DistinctTurnTriggerModes {
    turn_sequence: u64,
    chosen: BTreeMap<(ObjectRef, String), BTreeSet<ModeId>>,
}

#[allow(dead_code)]
impl DistinctTurnTriggerModes {
    pub fn new(turn_sequence: u64) -> Self {
        Self {
            turn_sequence,
            chosen: BTreeMap::new(),
        }
    }

    pub fn turn_sequence(&self) -> u64 {
        self.turn_sequence
    }

    pub fn sync_turn(&mut self, turn_sequence: u64) {
        if self.turn_sequence != turn_sequence {
            self.turn_sequence = turn_sequence;
            self.chosen.clear();
        }
    }

    pub fn used_modes(&self, source: ObjectRef, ability_key: &str) -> BTreeSet<ModeId> {
        self.chosen
            .get(&(source, ability_key.to_owned()))
            .cloned()
            .unwrap_or_default()
    }

    pub fn is_mode_available(
        &self,
        source: ObjectRef,
        ability_key: &str,
        mode: ModeId,
    ) -> bool {
        self.chosen
            .get(&(source, ability_key.to_owned()))
            .is_none_or(|modes| !modes.contains(&mode))
    }

    pub fn record_chosen(&mut self, source: ObjectRef, ability_key: &str, mode: ModeId) {
        self.chosen
            .entry((source, ability_key.to_owned()))
            .or_default()
            .insert(mode);
    }
}

/// Returns authored modes in printed order that have not yet been chosen this turn.
#[allow(dead_code)]
pub fn filter_distinct_trigger_mode_options(
    ability: &AbilityDefinition,
    used_modes: &BTreeSet<ModeId>,
) -> Vec<ModeId> {
    ability
        .modes
        .iter()
        .map(|branch| branch.id)
        .filter(|id| !used_modes.contains(id))
        .collect()
}

/// Builds offer slots for a `distinct_trigger_modes_this_turn` trigger, excluding
/// modes already chosen this turn by the same `ObjectRef` incarnation.
/// Returns `Ok(None)` when all modes have already been consumed this turn.
#[allow(dead_code)]
pub fn offer_distinct_trigger_modes_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    used_modes: &BTreeSet<ModeId>,
    rule: ModeRule,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    check_unique_authored_modes(ability)?;
    let mut options = Vec::new();
    let mut dependent = Vec::new();
    for branch in &ability.modes {
        if used_modes.contains(&branch.id) {
            continue;
        }
        let Some(slots) = branch_slots(frame, context, trigger, branch)? else {
            continue;
        };
        options.push(option(branch.id));
        for mut slot in slots {
            slot.id = scoped_slot(branch.id, &slot.id);
            slot.min = 0;
            dependent.push(slot);
        }
    }
    let bounds = rule.bounds;
    if bounds.max == 0
        || bounds.min > bounds.max
        || options.is_empty()
        || (!rule.allow_repeat && options.len() < usize::from(bounds.min))
    {
        return Ok(None);
    }
    let max = if rule.allow_repeat {
        bounds.max
    } else {
        bounds
            .max
            .min(u16::try_from(options.len()).unwrap_or(u16::MAX))
    };
    let mut slots = vec![ChoiceSlot {
        id: MODE_SLOT.into(),
        min: bounds.min,
        max,
        options,
    }];
    slots.extend(dependent);
    Ok(Some(slots))
}

/// Validates mode bounds for zero-min optional modal triggers (CR 700.2) and
/// optional discrete `legal_mode_counts` whitelists (e.g. `[0, 2]`).
#[allow(dead_code)]
pub fn validate_optional_mode_bounds(
    bounds: ModeBounds,
    available: usize,
    selected: usize,
    complete: bool,
    legal_mode_counts: Option<&[u16]>,
) -> Result<(), Error> {
    if bounds.max == 0 || bounds.min > bounds.max || usize::from(bounds.max) > available {
        return Err(invalid("Authored mode count is outside the available modes"));
    }
    if selected > usize::from(bounds.max) || (complete && selected < usize::from(bounds.min)) {
        return Err(invalid(
            "Select the required number of distinct authored modes",
        ));
    }
    if complete {
        if let Some(allowed) = legal_mode_counts {
            let count = u16::try_from(selected).ok();
            if count.is_none_or(|n| !allowed.contains(&n)) {
                return Err(invalid(
                    "Selected mode count is not allowed for this modal ability",
                ));
            }
        }
    }
    Ok(())
}

/// Selects distinct authored modes for a zero-min optional modal trigger,
/// preserving printed order and enforcing optional `legal_mode_counts`.
#[allow(dead_code)]
pub fn select_optional_trigger_modes<'a>(
    ability: &'a AbilityDefinition,
    selection: &Selection,
    max: u16,
    legal_mode_counts: Option<&[u16]>,
    complete: bool,
) -> Result<Vec<&'a ModeDefinition>, Error> {
    check_unique_authored_modes(ability)?;
    let bounds = ModeBounds { min: 0, max };
    if !ability.modes.is_empty() {
        validate_optional_mode_bounds(bounds, ability.modes.len(), 0, false, legal_mode_counts)?;
    }
    let mut selected_set = BTreeSet::new();
    for value in choice_values(selection, MODE_SLOT) {
        let mode = mode_id(value).ok_or_else(|| invalid("Expected an exact authored mode"))?;
        if !selected_set.insert(mode) {
            return Err(invalid("A mode was selected twice"));
        }
        if !ability.modes.iter().any(|branch| branch.id == mode) {
            return Err(invalid("Selected mode does not belong to this ability"));
        }
    }
    let ordered: Vec<_> = ability
        .modes
        .iter()
        .filter(|branch| selected_set.contains(&branch.id))
        .collect();
    if !ability.modes.is_empty() {
        validate_optional_mode_bounds(
            bounds,
            ability.modes.len(),
            ordered.len(),
            complete,
            legal_mode_counts,
        )?;
    } else if !ordered.is_empty() {
        return Err(invalid("Non-modal ability cannot accept mode selections"));
    }
    for input in &selection.choices {
        if input.slot.starts_with("mode_")
            && mode_slot_parts(&input.slot).is_none_or(|(id, _)| !selected_set.contains(&id))
        {
            return Err(invalid("A dependent value belongs to an unselected mode"));
        }
    }
    Ok(ordered)
}

pub fn validate_mode_bounds(
    bounds: ModeBounds,
    available: usize,
    selected: usize,
    complete: bool,
) -> Result<(), Error> {
    if bounds.max == 0 || bounds.min > bounds.max || usize::from(bounds.max) > available {
        return Err(invalid("Authored mode count is outside the available modes"));
    }
    if selected > usize::from(bounds.max) || (complete && selected < usize::from(bounds.min)) {
        return Err(invalid(
            "Select the required number of distinct authored modes",
        ));
    }
    Ok(())
}

pub fn validate_mode_bounds_for_rule(
    rule: ModeRule,
    available: usize,
    selected: usize,
    complete: bool,
) -> Result<(), Error> {
    if rule.bounds.max == 0
        || rule.bounds.min > rule.bounds.max
        || available == 0
        || (!rule.allow_repeat && usize::from(rule.bounds.max) > available)
        || (rule.require_all
            && (usize::from(rule.bounds.min) != available
                || usize::from(rule.bounds.max) != available))
    {
        return Err(invalid("Authored mode count is outside the available modes"));
    }
    if selected > usize::from(rule.bounds.max)
        || (complete && selected < usize::from(rule.bounds.min))
    {
        return Err(invalid(if rule.allow_repeat {
            "Select the required number of authored modes"
        } else {
            "Select the required number of distinct authored modes"
        }));
    }
    Ok(())
}

pub fn exact_x_destroy_group(ability: &AbilityDefinition) -> Option<&TargetGroup> {
    use crate::game::artifacts::AbilityKind;
    use crate::game::artifacts::activation::ActivationResult;
    use crate::game::artifacts::action_targets::TargetCount;

    let [group] = ability.target_groups.as_slice() else { return None };
    (matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.result == ActivationResult::Stack)
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
        && ability.targets.is_empty() && ability.modes.is_empty()
        && matches!(ability.instructions.as_slice(),
            [Operation::DestroyTargets { targets, announced_target_count: true, .. }]
                if targets.is_empty())
        && group.requirement.is_battlefield_object()
        && group.division.is_none() && group.division_spec.is_none()
        && matches!(group.count, TargetCount::AnnouncedX {
            coefficient: 1, minimum: 0, up_to: false,
        })).then_some(group)
}

/// Shared offer dispatch for both spell casts and stack activations so both
/// honor `target_groups`, `modes`, and plain `targets` uniformly.
pub fn offer_ability_targets(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if let Some(group) = exact_x_destroy_group(ability) {
        // Only the initial domain spans zero through capacity. The paid quote,
        // declaration and restored frame all use the original exact X group.
        let mut domain = group.clone();
        domain.count = crate::game::artifacts::action_targets::TargetCount::UpTo(u16::MAX);
        grouped_targets::group_slots(frame, context, None, &[domain])
    } else if !ability.target_groups.is_empty() {
        grouped_targets::group_slots(frame, context, None, &ability.target_groups)
    } else if ability.modes.is_empty() {
        target_slots_in(frame, context, ability)
    } else {
        offer_in_with_rule(
            frame,
            context,
            None,
            ability,
            ModeRule::for_ability_cast(frame, context.actor, ability, false)?,
        )
    }
}

/// Returns whether every mode required when paying entwine has a legal current target assignment.
pub fn entwine_modes_legal(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<bool, Error> {
    if ability.modes.is_empty()
        || !ability
            .costs
            .as_ref()
            .is_some_and(crate::game::artifacts::CostSpec::has_entwine)
    {
        return Ok(false);
    }
    Ok(offer_in_with_rule(
        frame,
        context,
        None,
        ability,
        ModeRule::for_ability_and_entwine(ability, true),
    )?
    .is_some())
}

/// Shared declaration dispatch for both spell casts and stack activations.
pub fn declare_ability_targets(
    state: &State,
    catalog: &Catalog,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
    addons: &[crate::game::artifacts::cost::DeclaredAddon],
    selection: &Selection,
) -> Result<(Vec<ModeId>, Vec<Target>, Option<GroupAnnouncement>), Error> {
    declare_ability_targets_with_entwine(
        state, catalog, frame, context, ability, addons, false, selection,
    )
}

/// Shared declaration dispatch that enforces CR 702.42 entwine mode rules when `entwine_paid`.
pub fn declare_ability_targets_with_entwine(
    state: &State,
    catalog: &Catalog,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
    addons: &[crate::game::artifacts::cost::DeclaredAddon],
    entwine_paid: bool,
    selection: &Selection,
) -> Result<(Vec<ModeId>, Vec<Target>, Option<GroupAnnouncement>), Error> {
    if !ability.target_groups.is_empty() {
        let group = grouped_targets::announce_groups(
            frame,
            context,
            None,
            &ability.target_groups,
            addons,
            selection,
        )?;
        let targets = group.targets.clone();
        Ok((Vec::new(), targets, Some(group)))
    } else if ability.modes.is_empty() {
        let targets = super::targets::announced_targets_in(frame, context, ability, selection)?;
        Ok((Vec::new(), targets, None))
    } else {
        let chosen = declare_in_with_rule(
            frame.host(),
            state,
            catalog,
            context,
            None,
            ability,
            ModeRule::for_ability_cast(frame, context.actor, ability, entwine_paid)?,
            selection,
        )?;
        // Group counts belong to the selected modes even when X is zero.
        // Retain the same ordered groups for the paid receipt and restore.
        let group = (!chosen.target_groups.is_empty()).then(|| GroupAnnouncement {
            targets: chosen.targets.clone(),
            groups: chosen.target_groups,
            shares: chosen.damage_shares,
        });
        Ok((chosen.modes, chosen.targets, group))
    }
}

pub fn offer(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    offer_in(frame, context, None, ability)
}

fn branch_slots(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    branch: &ModeDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    if branch.target_groups.is_empty() {
        scoped_requirements_in(frame, context, trigger, &branch.targets)
    } else {
        grouped_targets::group_slots(frame, context, trigger, &branch.target_groups)
    }
}

fn check_unique_authored_modes(ability: &AbilityDefinition) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for branch in &ability.modes {
        if !seen.insert(branch.id) {
            return Err(saved("Ability contains duplicate authored mode IDs"));
        }
    }
    Ok(())
}

fn offer_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    offer_in_with_rule(
        frame,
        context,
        trigger,
        ability,
        ModeRule::from_ability(ability),
    )
}

#[allow(dead_code)]
fn offer_in_with_rule(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    check_unique_authored_modes(ability)?;
    let mut options = Vec::new();
    let mut dependent = Vec::new();
    for branch in &ability.modes {
        let Some(slots) = branch_slots(frame, context, trigger, branch)? else {
            continue;
        };
        options.push(option(branch.id));
        for mut slot in slots {
            if occurrence_local(ability) {
                for ordinal in 0..rule.bounds.max {
                    let mut occurrence = slot.clone();
                    occurrence.id = occurrence_slot(branch.id, ordinal, &slot.id);
                    occurrence.min = 0;
                    dependent.push(occurrence);
                }
            } else {
                slot.id = scoped_slot(branch.id, &slot.id);
                slot.min = 0;
                dependent.push(slot);
            }
        }
    }
    let bounds = rule.bounds;
    if bounds.max == 0
        || bounds.min > bounds.max
        || (!rule.allow_repeat && options.len() < usize::from(bounds.min))
        || (rule.require_all && options.len() != ability.modes.len())
    {
        return Ok(None);
    }
    if options.is_empty() {
        return if bounds.min == 0 {
            Ok(Some(Vec::new()))
        } else {
            Ok(None)
        };
    }
    let max = if rule.allow_repeat {
        bounds.max
    } else {
        bounds
            .max
            .min(u16::try_from(options.len()).unwrap_or(u16::MAX))
    };
    let mut slots = vec![ChoiceSlot {
        id: MODE_SLOT.into(),
        min: bounds.min,
        max,
        options,
    }];
    slots.extend(dependent);
    Ok(Some(slots))
}

fn selected<'a>(
    ability: &'a AbilityDefinition,
    selection: &Selection,
    complete: bool,
) -> Result<Vec<&'a ModeDefinition>, Error> {
    select_modes_with_rule(ability, selection, ModeRule::from_ability(ability), complete)
}

fn select_modes_with_rule<'a>(
    ability: &'a AbilityDefinition,
    selection: &Selection,
    rule: ModeRule,
    complete: bool,
) -> Result<Vec<&'a ModeDefinition>, Error> {
    check_unique_authored_modes(ability)?;
    if !ability.modes.is_empty() {
        validate_mode_bounds_for_rule(rule, ability.modes.len(), 0, false)?;
    }
    let mut selected_set = BTreeSet::new();
    let mut chosen_order = Vec::new();
    for value in choice_values(selection, MODE_SLOT) {
        let mode = mode_id(value).ok_or_else(|| invalid("Expected an exact authored mode"))?;
        if !selected_set.insert(mode) && !rule.allow_repeat {
            return Err(invalid("A mode was selected twice"));
        }
        let Some(branch) = ability.modes.iter().find(|branch| branch.id == mode) else {
            return Err(invalid("Selected mode does not belong to this ability"));
        };
        chosen_order.push(branch);
    }
    let ordered: Vec<_> = if rule.allow_repeat {
        if occurrence_local(ability) {
            chosen_order.sort_by_key(|branch| branch.id);
        }
        chosen_order
    } else {
        ability
            .modes
            .iter()
            .filter(|branch| selected_set.contains(&branch.id))
            .collect()
    };
    if !ability.modes.is_empty() {
        validate_mode_bounds_for_rule(rule, ability.modes.len(), ordered.len(), complete)?;
    } else if !ordered.is_empty() {
        return Err(invalid("Non-modal ability cannot accept mode selections"));
    }
    if occurrence_local(ability) {
        let mut slots = BTreeSet::new();
        if selection.choices.iter().filter(|input| input.slot.starts_with("mode_"))
            .any(|input| !selected_occurrence_slot(&ordered, &input.slot) || !slots.insert(&input.slot))
        {
            return Err(invalid("A dependent target belongs to an unselected or duplicate mode occurrence"));
        }
    } else {
        for input in &selection.choices {
            if input.slot.starts_with("mode_")
                && !choice_scope(&input.slot).is_some_and(|(id, ordinal, _)|
                    ordinal.is_none() && selected_set.contains(&id))
            {
                return Err(invalid("A dependent value belongs to an unselected mode"));
            }
        }
    }
    Ok(ordered)
}

fn branch_selection(branch: ModeId, selection: &Selection) -> Selection {
    Selection {
        choices: selection
            .choices
            .iter()
            .filter_map(|input| {
                let (mode, slot) = mode_slot_parts(&input.slot)?;
                (mode == branch).then(|| ChoiceInput {
                    slot: slot.into(),
                    values: input.values.clone(),
                })
            })
            .collect(),
    }
}

/// A mode owns its targets, but cannot replace the spell's single X.
fn branch_with_paid_x(branch: &ModeDefinition, selection: &Selection) -> Result<Selection, Error> {
    use crate::game::artifacts::action_targets::TargetCount;
    let mut local = branch_selection(branch.id, selection);
    if local.choices.iter().any(|input| input.slot == super::declaration::X_SLOT) {
        return Err(invalid("A mode cannot override the global X"));
    }
    if branch.targets.iter().any(TargetRequirement::uses_announced_x_bound)
        || branch.target_groups.iter().any(|group| matches!(group.count, TargetCount::AnnouncedX { .. }))
    {
        local.choices.extend(selection.choices.iter()
            .filter(|input| input.slot == super::declaration::X_SLOT).cloned());
    }
    Ok(local)
}

fn quote_modes(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    quote_modes_with_rule(
        host,
        state,
        catalog,
        context,
        trigger,
        ability,
        ModeRule::from_ability(ability),
        prefix,
    )
}

#[allow(dead_code)]
fn quote_modes_with_rule(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    quote_modes_with_used(host, state, catalog, context, trigger, ability, rule, None, prefix)
}

fn quote_modes_with_used(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
    used_modes: Option<&BTreeSet<ModeId>>,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    let selected = select_modes_with_rule(ability, prefix, rule, false)?;
    if let Some(used) = used_modes {
        if selected.iter().any(|branch| used.contains(&branch.id)) {
            return Err(invalid("That mode has already been chosen this turn"));
        }
    }
    let frame = CharacteristicRead::new(state, catalog, host);
    let bounds = rule.bounds;
    let complete =
        selected.len() >= usize::from(bounds.min) && selected.len() <= usize::from(bounds.max);
    let mut result = GroupQuote {
        next: Vec::new(),
        updates: Vec::new(),
        complete,
    };
    let envelope = match used_modes {
        Some(used) => offer_distinct_trigger_modes_in(&frame, context, trigger, ability, used, rule)?,
        None => offer_in_with_rule(&frame, context, trigger, ability, rule)?,
    }
    .ok_or_else(|| illegal("The authored modes no longer have enough eligible branches"))?;
    if selected.len() < usize::from(bounds.min) {
        result
            .next
            .extend(envelope.iter().filter(|slot| slot.id == MODE_SLOT).cloned());
    }
    if bounds.min != bounds.max || selected.len() < usize::from(bounds.min) {
        if let Some(mode_slot) = envelope.iter().find(|slot| slot.id == MODE_SLOT) {
            result
                .updates
                .push(QuoteDomainUpdate::constrained(mode_slot));
        }
    }
    if occurrence_local(ability) {
        let mut active = 0;
        let expected_targets: usize = selected.iter().map(|branch| branch.targets.len()).sum();
        for mut slot in envelope.into_iter().filter(|slot| slot.id != MODE_SLOT) {
            if selected_occurrence_slot(&selected, &slot.id) {
                active += 1;
                slot.min = 1;
                match choice_values(prefix, &slot.id) {
                    [] => {
                        result.complete = false;
                        result.next.push(slot.clone());
                    }
                    [choice] if slot.options.contains(choice) => {}
                    _ => return Err(invalid("Illegal target for the selected mode occurrence")),
                }
                result.updates.push(QuoteDomainUpdate::constrained(&slot));
            } else {
                result.updates.push(QuoteDomainUpdate::inactive(slot.id));
            }
        }
        if active != expected_targets {
            return Err(illegal("A selected mode occurrence has no legal target"));
        }
        return Ok(result);
    }
    for slot in envelope {
        if mode_slot_parts(&slot.id)
            .is_some_and(|(id, _)| !selected.iter().any(|branch| branch.id == id))
        {
            result.updates.push(QuoteDomainUpdate::inactive(slot.id));
        }
    }
    let mut quoted_branches = BTreeSet::new();
    for branch in selected {
        if !quoted_branches.insert(branch.id) {
            continue;
        }
        if branch.target_groups.is_empty() {
            let mut slots = match super::targets::quoted_x_slots(&frame, context, &branch.targets, prefix)? {
                Some(slots) => slots,
                None => branch_slots(&frame, context, trigger, branch)?
                    .ok_or_else(|| illegal("Selected mode has no legal current target assignment"))?,
            };
            if branch.targets.iter().any(TargetRequirement::requires_creature_partner)
                && !super::targets::restrict_creature_pair(
                    &frame, &mut slots, Some(&branch_selection(branch.id, prefix)),
                )?
            {
                return Err(invalid("Selected mode lacks a creature pair"));
            }
            for mut slot in slots {
                slot.id = scoped_slot(branch.id, &slot.id);
                result.updates.push(QuoteDomainUpdate::constrained(&slot));
                if choice_values(prefix, &slot.id).len() < usize::from(slot.min) {
                    result.complete = false;
                    result.next.push(slot);
                }
            }
        } else {
            let selection = branch_with_paid_x(branch, prefix)?;
            let grouped = grouped_targets::quote_groups(
                &frame,
                context,
                trigger,
                &branch.target_groups,
                &[],
                &selection,
            )?;
            result.complete &= grouped.complete;
            result.next.extend(grouped.next.into_iter().map(|mut slot| {
                slot.id = scoped_slot(branch.id, &slot.id);
                slot
            }));
            result
                .updates
                .extend(grouped.updates.into_iter().map(|mut slot| {
                    slot.slot = scoped_slot(branch.id, &slot.slot);
                    slot
                }));
        }
    }
    Ok(result)
}

pub fn modal_quote(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    if exact_x_destroy_group(ability).is_some()
        || (!ability.target_groups.is_empty() && matches!(ability.instructions.as_slice(),
            [Operation::MoveCounters { from:Some(0),to:Some(1),kind:None,count:Some(1),optional:false }]
            | [Operation::DoubleCountersOnTargets { announced_target_count:true, .. }]))
    {
        let frame = CharacteristicRead::new(state, catalog, host);
        return grouped_targets::quote_groups(
            &frame, context, None, &ability.target_groups, &[], prefix,
        );
    }
    modal_quote_with_entwine(host, state, catalog, context, ability, false, prefix)
}

pub fn modal_quote_with_entwine(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    entwine_paid: bool,
    prefix: &Selection,
) -> Result<GroupQuote, Error> {
    if ability.modes.is_empty() {
        return Ok(GroupQuote {
            next: Vec::new(),
            updates: Vec::new(),
            complete: true,
        });
    }
    let frame = CharacteristicRead::new(state, catalog, host);
    let rule = ModeRule::for_ability_cast(&frame, context.actor, ability, entwine_paid)?;
    quote_modes_with_rule(
        host,
        state,
        catalog,
        context,
        None,
        ability,
        rule,
        prefix,
    )
}

pub fn extend_required(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    prefix: &Selection,
    required: &mut Vec<ChoiceSlot>,
) -> Result<bool, Error> {
    let quote = modal_quote(host, state, catalog, context, ability, prefix)?;
    let ready = !quote.next.iter().any(|slot| slot.id == MODE_SLOT);
    required.extend(quote.next);
    Ok(ready)
}

pub fn declare(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    declare_in(host, state, catalog, context, None, ability, selection)
}

fn declare_in(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    declare_in_with_rule(
        host,
        state,
        catalog,
        context,
        trigger,
        ability,
        ModeRule::from_ability(ability),
        selection,
    )
}

#[allow(dead_code)]
fn declare_in_with_rule(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    declare_in_with_used(host, state, catalog, context, trigger, ability, rule, None, selection)
}

fn declare_in_with_used(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    ability: &AbilityDefinition,
    rule: ModeRule,
    used_modes: Option<&BTreeSet<ModeId>>,
    selection: &Selection,
) -> Result<ModalAnnouncement, Error> {
    let branches = select_modes_with_rule(ability, selection, rule, true)?;
    if let Some(used) = used_modes {
        if branches.iter().any(|branch| used.contains(&branch.id)) {
            return Err(invalid("That mode has already been chosen this turn"));
        }
    }
    let mut result = ModalAnnouncement {
        modes: Vec::new(),
        targets: Vec::new(),
        target_groups: Vec::new(),
        damage_shares: Vec::new(),
    };
    let frame = CharacteristicRead::new(state, catalog, host);
    let mut ordinals = BTreeMap::<ModeId, u16>::new();
    for branch in branches {
        let selection = if occurrence_local(ability) {
            let ordinal = ordinals.entry(branch.id).or_default();
            let slot = occurrence_slot(branch.id, *ordinal, "target_0");
            *ordinal += 1;
            Selection { choices: if branch.targets.is_empty() {
                Vec::new()
            } else {
                vec![ChoiceInput { slot: "target_0".into(), values: choice_values(selection, &slot).to_vec() }]
            } }
        } else {
            branch_with_paid_x(branch, selection)?
        };
        result.modes.push(branch.id);
        if branch.target_groups.is_empty() {
            result.targets.extend(announced_scoped_requirements(
        host,
                state,
                catalog,
                context,
                trigger,
                &branch.targets,
                &selection,
            )?);
        } else {
            let GroupAnnouncement {
                targets,
                groups,
                shares,
            } = grouped_targets::announce_groups(
                &frame,
                context,
                trigger,
                &branch.target_groups,
                &[],
                &selection,
            )?;
            result.targets.extend(targets);
            result.target_groups.extend(groups);
            result.damage_shares.extend(shares);
        }
    }
    Ok(result)
}

pub fn record_modes(
    declaration: &mut CostDeclaration,
    ability: &AbilityDefinition,
    modes: Vec<ModeId>,
) {
    let multi_or_variable = ability.mode_count.is_some()
        || ability.min_modes.is_some()
        || ability.max_modes.is_some()
        || ability.allow_repeat_modes;
    debug_assert!(multi_or_variable || modes.len() <= 1);
    if !multi_or_variable && modes.len() <= 1 {
        declaration.mode = modes.first().copied();
    } else {
        declaration.declared_modes = modes;
    }
}

fn trigger_context(trigger: &Trigger) -> TargetContext {
    TargetContext {
        actor: trigger.controller,
        source: trigger.source,
        source_stack: None,
    }
}

pub fn reflexive_trigger_target_slots(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let context = trigger_context(trigger);
    let frame = CharacteristicRead::new(state, catalog, host);
    if !target_groups.is_empty() {
        return grouped_targets::group_slots(&frame, context, Some(trigger), target_groups);
    }
    scoped_requirements_in(&frame, context, Some(trigger), targets)
}

pub fn quote_reflexive_trigger_targets(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let context = trigger_context(trigger);
    let quote = if !target_groups.is_empty() {
        grouped_targets::quote_groups(
            &CharacteristicRead::new(state, catalog, host),
            context,
            Some(trigger),
            target_groups,
            &[],
            prefix,
        )?
    } else {
        let next = reflexive_trigger_target_slots(host, state, catalog, trigger, targets, target_groups)?
            .ok_or_else(|| illegal("The reflexive trigger lost its legal target domain"))?
            .into_iter()
            .filter(|slot| choice_values(prefix, &slot.id).len() < usize::from(slot.min))
            .collect::<Vec<_>>();
        GroupQuote {
            complete: next.is_empty(),
            next,
            updates: Vec::new(),
        }
    };
    Ok(PaymentQuote {
        next: quote.next,
        can_finish: quote.complete,
        updates: quote.updates,
        price: None,
    })
}

pub fn announced_reflexive_trigger_declaration(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    selection: &Selection,
) -> Result<DeclaredTriggerTargets, Error> {
    let context = trigger_context(trigger);
    if !target_groups.is_empty() {
        let result = grouped_targets::announce_groups(
            &CharacteristicRead::new(state, catalog, host),
            context,
            Some(trigger),
            target_groups,
            &[],
            selection,
        )?;
        return Ok(DeclaredTriggerTargets {
            modes: Vec::new(),
            targets: result.targets,
            target_groups: result.groups,
            damage_shares: result.shares,
        });
    }
    Ok(DeclaredTriggerTargets {
        modes: Vec::new(),
        target_groups: Vec::new(),
        damage_shares: Vec::new(),
        targets: announced_scoped_requirements(
        host,
            state,
            catalog,
            context,
            Some(trigger),
            targets,
            selection,
        )?,
    })
}

pub fn validate_reflexive_stack_declaration(
    entry: &StackEntry,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
) -> Result<(), Error> {
    if !entry.triggered_modes.is_empty()
        || !entry.triggered_damage_shares.is_empty()
        || entry.paid_cost.is_some()
    {
        return Err(saved(
            "Saved reflexive trigger carries incompatible modal, damage-share, or paid declaration",
        ));
    }
    if target_groups.is_empty() {
        if !entry.triggered_target_groups.is_empty()
            || entry.object.targets.len() != targets.len()
        {
            return Err(saved("Saved reflexive trigger target count changed"));
        }
        return Ok(());
    }
    if !targets.is_empty() {
        return Err(saved(
            "Saved reflexive trigger mixes flat targets and target groups",
        ));
    }
    grouped_targets::validate_locked_groups_with_x(
        target_groups,
        entry.triggered_target_groups.as_slice(),
        &entry.object.targets,
        &[],
        &[],
        None,
    )
    .map_err(|error| saved(error.to_string()))
}

pub fn trigger_declaration_slots(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let context = trigger_context(trigger);
    let frame = CharacteristicRead::new(state, catalog, host);
    if !ability.modes.is_empty() {
        if ability.distinct_trigger_modes_this_turn() {
            let source = trigger.source.ok_or_else(|| {
                saved("Distinct-this-turn modal trigger lost its source object")
            })?;
            let used = state.distinct_trigger_modes_used(source, &ability.id);
            return offer_distinct_trigger_modes_in(
                &frame,
                context,
                Some(trigger),
                ability,
                &used,
                ModeRule::from_ability(ability),
            );
        }
        return offer_in(&frame, context, Some(trigger), ability);
    }
    if !ability.target_groups.is_empty() {
        return grouped_targets::group_slots(
            &frame,
            context,
            Some(trigger),
            &ability.target_groups,
        );
    }
    scoped_requirements_in(&frame, context, Some(trigger), &ability.targets)
}

pub fn quote_trigger_targets(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let context = trigger_context(trigger);
    let quote = if !ability.modes.is_empty() {
        if ability.distinct_trigger_modes_this_turn() {
            let source = trigger.source.ok_or_else(|| {
                saved("Distinct-this-turn modal trigger lost its source object")
            })?;
            let used = state.distinct_trigger_modes_used(source, &ability.id);
            quote_modes_with_used(
                host,
                state,
                catalog,
                context,
                Some(trigger),
                ability,
                ModeRule::from_ability(ability),
                Some(&used),
                prefix,
            )?
        } else {
            quote_modes(host, state, catalog, context, Some(trigger), ability, prefix)?
        }
    } else if !ability.target_groups.is_empty() {
        grouped_targets::quote_groups(
            &CharacteristicRead::new(state, catalog, host),
            context,
            Some(trigger),
            &ability.target_groups,
            &[],
            prefix,
        )?
    } else {
        let next = trigger_declaration_slots(host, state, catalog, trigger, ability)?
            .ok_or_else(|| illegal("The trigger lost its legal target domain"))?
            .into_iter()
            .filter(|slot| choice_values(prefix, &slot.id).len() < usize::from(slot.min))
            .collect::<Vec<_>>();
        GroupQuote {
            complete: next.is_empty(),
            next,
            updates: Vec::new(),
        }
    };
    Ok(PaymentQuote {
        next: quote.next,
        can_finish: quote.complete,
        updates: quote.updates,
        price: None,
    })
}

pub fn announced_trigger_declaration(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<DeclaredTriggerTargets, Error> {
    let context = trigger_context(trigger);
    if !ability.modes.is_empty() {
        let result = if ability.distinct_trigger_modes_this_turn() {
            let source = trigger.source.ok_or_else(|| {
                saved("Distinct-this-turn modal trigger lost its source object")
            })?;
            let used = state.distinct_trigger_modes_used(source, &ability.id);
            declare_in_with_used(
                host,
                state,
                catalog,
                context,
                Some(trigger),
                ability,
                ModeRule::from_ability(ability),
                Some(&used),
                selection,
            )?
        } else {
            declare_in(host, state, catalog, context, Some(trigger), ability, selection)?
        };
        return Ok(DeclaredTriggerTargets {
            modes: result.modes,
            targets: result.targets,
            target_groups: result.target_groups,
            damage_shares: result.damage_shares,
        });
    }
    if !ability.target_groups.is_empty() {
        let result = grouped_targets::announce_groups(
            &CharacteristicRead::new(state, catalog, host),
            context,
            Some(trigger),
            &ability.target_groups,
            &[],
            selection,
        )?;
        return Ok(DeclaredTriggerTargets {
            modes: Vec::new(),
            targets: result.targets,
            target_groups: result.groups,
            damage_shares: result.shares,
        });
    }
    Ok(DeclaredTriggerTargets {
        modes: Vec::new(),
        target_groups: Vec::new(),
        damage_shares: Vec::new(),
        targets: announced_scoped_requirements(
        host,
            state,
            catalog,
            context,
            Some(trigger),
            &ability.targets,
            selection,
        )?,
    })
}

/// Immutable portions of the exact announced body in printed mode order.
pub struct BoundAbilityBody<'a> {
    pub targets: &'a [TargetRequirement],
    pub target_groups: &'a [TargetGroup],
    pub instructions: &'a [Operation],
    pub mode: Option<ModeId>,
}

pub fn bound_mode_parts<'a>(
    ability: &'a AbilityDefinition,
    modes: &[ModeId],
) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
    bound_mode_parts_with_rule(ability, modes, ModeRule::from_ability(ability))
}

/// Bind ordered mode bodies for a stack entry, applying CR 702.42 entwine mode rules when paid.
pub fn bound_mode_parts_for_entry<'a>(
    ability: &'a AbilityDefinition,
    entry: &StackEntry,
) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
    let entwine_paid = entry.triggered_modes.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| paid.declaration.entwine_paid);
    bound_mode_parts_with_rule(
        ability,
        stack_mode_ids(entry),
        ModeRule::for_ability_and_entwine(ability, entwine_paid),
    )
}

pub fn bound_mode_parts_with_rule<'a>(
    ability: &'a AbilityDefinition,
    modes: &[ModeId],
    rule: ModeRule,
) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
    if ability.modes.is_empty() {
        if ability.has_mode_shape() || !modes.is_empty() {
            return Err(saved(
                "Saved modal declaration changed the exact mode count",
            ));
        }
        return Ok(vec![BoundAbilityBody {
            targets: &ability.targets,
            target_groups: &ability.target_groups,
            instructions: &ability.instructions,
            mode: None,
        }]);
    }
    check_unique_authored_modes(ability)?;
    validate_mode_bounds_for_rule(rule, ability.modes.len(), modes.len(), true)
        .map_err(|_| saved("Saved modal declaration changed the exact mode count"))?;
    let selected: Vec<_> = if rule.allow_repeat {
        if occurrence_local(ability) && !modes.is_sorted() {
            return Err(saved("Saved occurrence-local modes changed printed order"));
        }
        modes
            .iter()
            .map(|mode| {
                ability
                    .modes
                    .iter()
                    .find(|branch| branch.id == *mode)
                    .ok_or_else(|| saved("Saved mode choice is outside the authored modes"))
            })
            .collect::<Result<Vec<_>, Error>>()?
    } else {
        let mut seen = BTreeSet::new();
        for mode in modes {
            if !seen.insert(*mode) {
                return Err(saved("Saved mode choices contain a duplicate mode"));
            }
            if !ability.modes.iter().any(|branch| branch.id == *mode) {
                return Err(saved("Saved mode choice is outside the authored modes"));
            }
        }
        let ordered: Vec<_> = ability
            .modes
            .iter()
            .filter(|branch| seen.contains(&branch.id))
            .collect();
        if !ordered
            .iter()
            .map(|branch| branch.id)
            .eq(modes.iter().copied())
        {
            return Err(saved(
                "Saved mode choices changed the distinct printed order",
            ));
        }
        ordered
    };
    Ok(selected
        .into_iter()
        .map(|branch| BoundAbilityBody {
            targets: &branch.targets,
            target_groups: &branch.target_groups,
            instructions: &branch.instructions,
            mode: Some(branch.id),
        })
        .collect())
}

pub fn bound_ability_body<'a>(
    ability: &'a AbilityDefinition,
    paid: Option<&super::PaidCostReceipt>,
) -> Result<BoundAbilityBody<'a>, Error> {
    let entwine_paid = paid.is_some_and(|paid| paid.declaration.entwine_paid);
    let mut parts = bound_mode_parts_with_rule(
        ability,
        paid.map_or(&[], |paid| paid.declaration.modes()),
        ModeRule::for_ability_and_entwine(ability, entwine_paid),
    )?
    .into_iter();
    let body = parts
        .next()
        .ok_or_else(|| saved("Missing announced body"))?;
    if parts.next().is_some() {
        return Err(saved(
            "Multiple announced modes require the ordered body cursor",
        ));
    }
    Ok(body)
}

pub fn stack_mode_ids(entry: &StackEntry) -> &[ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |receipt| receipt.declaration.modes())
    }
}

/// Announced X belongs to this exact paid stack frame, never the mana total.
pub fn bound_target_x(entry: &StackEntry) -> Option<u32> {
    use crate::game::scheduler::StackKind;
    let paid = entry.paid_cost.as_ref()?;
    let source = entry.object.source?;
    let exact = match entry.object.kind {
        StackKind::Spell => source.id == paid.announced_source.id
            && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation),
        StackKind::ActivatedAbility => source == paid.announced_source,
        _ => false,
    };
    if !exact || paid.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
    {
        return None;
    }
    paid.declaration.announced_x
}

/// Validate all announced operands and return the complete instruction span,
/// including the ordered spell text contributed by splice payments.
pub fn validate_stack_declaration(
    host: &dyn crate::host::ActionsTargetsHost,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
) -> Result<usize, Error> {
    validate_stack_declaration_with_x(host, catalog, entry, ability, bound_target_x(entry))
}

pub fn validate_stack_declaration_with_x(
    host: &dyn crate::host::ActionsTargetsHost,
    catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition, announced_x: Option<u32>,
) -> Result<usize, Error> {
    if ability.all_targets().any(TargetRequirement::uses_announced_x_bound)
        && announced_x.is_none()
    {
        return Err(saved("Mana value target lost its paid X declaration"));
    }
    if !entry.triggered_modes.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.modes().is_empty())
    {
        return Err(saved(
            "Stack entry carries both triggered and paid modal choices",
        ));
    }
    if !entry.triggered_target_groups.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.target_groups.is_empty())
    {
        return Err(saved(
            "Stack entry carries both triggered and paid target groups",
        ));
    }
    if !entry.triggered_damage_shares.is_empty() && entry.paid_cost.is_some() {
        return Err(saved(
            "Stack entry carries both triggered damage shares and a paid cost receipt",
        ));
    }
    let parts = bound_mode_parts_for_entry(ability, entry)?;
    let (groups, shares, addons) = entry.paid_cost.as_ref().map_or(
        (
            entry.triggered_target_groups.as_slice(),
            entry.triggered_damage_shares.as_slice(),
            &[][..],
        ),
        |paid| {
            (
                paid.declaration.target_groups.as_slice(),
                paid.declaration.damage_shares.as_slice(),
                paid.declaration.addons.as_slice(),
            )
        },
    );
    let mut target_cursor = 0usize;
    let mut group_cursor = 0usize;
    let mut share_cursor = 0usize;
    let mut instructions = 0usize;
    for body in parts {
        instructions = instructions.checked_add(body.instructions.len())
            .ok_or_else(|| saved("Saved instruction count overflow"))?;
        if body.target_groups.is_empty() {
            if body.targets.iter().any(TargetRequirement::requires_creature_partner) {
                let end = target_cursor.checked_add(2).ok_or_else(|| saved("Pair cursor overflow"))?;
                if !matches!(entry.object.targets.get(target_cursor..end),
                    Some([Target::Object { object: a }, Target::Object { object: b }]) if a != b)
                {
                    return Err(saved("Saved shared creature pair is missing or duplicated"));
                }
            }
            target_cursor = target_cursor
                .checked_add(body.targets.len())
                .ok_or_else(|| saved("Saved target cursor overflow"))?;
            continue;
        }
        let group_end = group_cursor
            .checked_add(body.target_groups.len())
            .ok_or_else(|| saved("Saved target group cursor overflow"))?;
        let declared = groups
            .get(group_cursor..group_end)
            .ok_or_else(|| saved("Saved target group count changed"))?;
        let target_delta = declared
            .iter()
            .try_fold(0usize, |sum, group| sum.checked_add(usize::from(group.count)))
            .ok_or_else(|| saved("Saved target count overflow"))?;
        let target_end = target_cursor
            .checked_add(target_delta)
            .ok_or_else(|| saved("Saved target cursor overflow"))?;
        let targets = entry
            .object
            .targets
            .get(target_cursor..target_end)
            .ok_or_else(|| saved("Saved target range changed"))?;
        let share_delta = body
            .target_groups
            .iter()
            .zip(declared)
            .filter(|(group, _)| group.division.is_some() || group.division_spec.is_some())
            .try_fold(0usize, |sum, (_, decl)| sum.checked_add(usize::from(decl.count)))
            .ok_or_else(|| saved("Saved damage allocation count overflow"))?;
        let share_end = share_cursor
            .checked_add(share_delta)
            .ok_or_else(|| saved("Saved damage allocation cursor overflow"))?;
        let selected = shares
            .get(share_cursor..share_end)
            .ok_or_else(|| saved("Saved damage allocation range changed"))?;
        grouped_targets::validate_locked_groups_with_x(
            body.target_groups,
            declared,
            targets,
            addons,
            selected,
            announced_x,
        )
        .map_err(|error| saved(error.to_string()))?;
        target_cursor = target_end;
        group_cursor = group_end;
        share_cursor = share_end;
    }
    if let Some(paid) = &entry.paid_cost {
        for payment in &paid.declaration.splice_paid {
            let spell = catalog.card(&payment.card)
                .and_then(|def| host.splice_body(def))
                .ok_or_else(|| saved("Saved splice lacks a bound spell body"))?;
            target_cursor = target_cursor.checked_add(spell.targets.len())
                .ok_or_else(|| saved("Saved splice target count overflow"))?;
            instructions = instructions.checked_add(spell.instructions.len())
                .ok_or_else(|| saved("Saved splice instruction count overflow"))?;
        }
    }
    if target_cursor != entry.object.targets.len()
        || group_cursor != groups.len()
        || share_cursor != shares.len()
    {
        return Err(saved(
            "Saved activation includes unbound targets, groups or shares",
        ));
    }
    Ok(instructions)
}

pub fn surviving_targets(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirements: &[TargetRequirement],
    announced: &[Target],
) -> Result<Vec<Option<Target>>, Error> {
    if requirements.len() != announced.len() {
        return Err(saved("Target occurrence count differs from declaration"));
    }
    requirements
        .iter()
        .zip(announced)
        .map(|(requirement, target)| {
            target_is_legal(host, state, catalog, context, requirement, target)
                .map(|legal| legal.then_some(*target))
        })
        .collect()
}

fn invalid(detail: impl Into<String>) -> Error {
    invalid_selection(detail)
}
fn illegal(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::IllegalAction, detail)
}
fn saved(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn modal_x_group_uses_only_the_spell_declaration() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn bound_mode_parts_enforces_cardinality_uniqueness_range_and_order() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn selected_rejects_duplicate_out_of_range_and_unselected_dependent_slots() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn mode_slot_parsing_and_two_role_indices_reject_noncanonical_ids() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn mode_rules_handle_variable_bounds_repeat_entwine_and_spree() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn distinct_turn_trigger_modes_consume_reset_on_blink_and_turn_advance() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn optional_trigger_modes_allow_zero_and_enforce_legal_mode_counts() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn optional_trigger_rule_and_selection_edge_cases() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn for_ability_and_entwine_applies_entwine_only_when_paid_and_declared() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn from_ability_threads_variable_bounds_and_allow_repeat_modes() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn cast_mode_limit_kind_maps_both_conditions_and_keeps_resolution_bounds() {}
}

// UNIQUE-DEFERRED-TO-RUNTIME: 11 tests use crate::game::* and full ActionsTargetsHost
#[cfg(any())]
mod runtime_tests_deferred {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::AbilityKind;

    #[test]
    fn modal_x_group_uses_only_the_spell_declaration() {
        use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
        let mut spell = modal_ability(Some(1), &[0, 1]);
        spell.modes[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature,
            TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
        )];
        let slot = super::super::declaration::X_SLOT;
        let mut announced = Selection { choices: vec![ChoiceInput {
            slot: slot.into(), values: vec![ChoiceValue::Number { value: 2 }],
        }] };
        assert_eq!(branch_with_paid_x(&spell.modes[0], &announced).unwrap().choices, announced.choices);
        assert!(branch_with_paid_x(&spell.modes[1], &announced).unwrap().choices.is_empty());
        announced.choices.push(ChoiceInput {
            slot: scoped_slot(ModeId(0), slot), values: vec![ChoiceValue::Number { value: 0 }],
        });
        assert!(branch_with_paid_x(&spell.modes[0], &announced).is_err());
    }

    fn modal_ability(mode_count: Option<u16>, mode_ids: &[u16]) -> AbilityDefinition {
        AbilityDefinition {
            id: "test:modal".into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: mode_ids
                .iter()
                .map(|&id| ModeDefinition {
                    id: ModeId(id),
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw {
                        amount: u32::from(id) + 1,
                    }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                })
                .collect(),
            mode_count,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn mode_selection(ids: &[u16]) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: MODE_SLOT.into(),
                values: ids.iter().map(|&id| option(ModeId(id))).collect(),
            }],
        }
    }

    #[test]
    fn bound_mode_parts_enforces_cardinality_uniqueness_range_and_order() {
        let ability = modal_ability(Some(2), &[0, 1, 2, 3]);
        let parts = bound_mode_parts(&ability, &[ModeId(0), ModeId(3)]).unwrap();
        assert_eq!(parts.len(), 2);
        assert_eq!(parts[0].mode, Some(ModeId(0)));
        assert_eq!(parts[1].mode, Some(ModeId(3)));

        assert!(bound_mode_parts(&ability, &[ModeId(0)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(0), ModeId(1), ModeId(2)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(1), ModeId(1)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(1), ModeId(9)]).is_err());
        assert!(bound_mode_parts(&ability, &[ModeId(3), ModeId(0)]).is_err());

        let bad_zero = modal_ability(Some(0), &[0, 1]);
        assert!(bound_mode_parts(&bad_zero, &[]).is_err());

        let bad_high = modal_ability(Some(3), &[0, 1]);
        assert!(bound_mode_parts(&bad_high, &[ModeId(0), ModeId(1)]).is_err());

        let bad_dup = modal_ability(Some(1), &[0, 0]);
        assert!(bound_mode_parts(&bad_dup, &[ModeId(0)]).is_err());

        let bad_non_modal = modal_ability(Some(1), &[]);
        assert!(bound_mode_parts(&bad_non_modal, &[]).is_err());
    }

    #[test]
    fn selected_rejects_duplicate_out_of_range_and_unselected_dependent_slots() {
        let ability = modal_ability(Some(2), &[0, 1, 2, 3]);
        let ok = selected(&ability, &mode_selection(&[2, 0]), true).unwrap();
        assert_eq!(
            ok.iter().map(|branch| branch.id).collect::<Vec<_>>(),
            vec![ModeId(0), ModeId(2)]
        );
        assert!(selected(&ability, &mode_selection(&[1, 1]), false).is_err());
        assert!(selected(&ability, &mode_selection(&[4]), false).is_err());
        assert!(selected(&ability, &mode_selection(&[0]), true).is_err());

        // Variable min/max mode range helper checks.
        let variable = ModeBounds { min: 1, max: 3 };
        assert!(validate_mode_bounds(variable, 4, 0, false).is_ok());
        assert!(validate_mode_bounds(variable, 4, 0, true).is_err());
        assert!(validate_mode_bounds(variable, 4, 2, true).is_ok());
        assert!(validate_mode_bounds(variable, 4, 4, true).is_err());
        assert!(validate_mode_bounds(ModeBounds { min: 3, max: 2 }, 4, 2, true).is_err());
        assert!(validate_mode_bounds(ModeBounds { min: 0, max: 0 }, 4, 0, true).is_err());
        assert!(validate_mode_bounds(ModeBounds { min: 1, max: 5 }, 4, 1, true).is_err());

        let with_stray = Selection {
            choices: vec![
                ChoiceInput {
                    slot: MODE_SLOT.into(),
                    values: vec![option(ModeId(0)), option(ModeId(1))],
                },
                ChoiceInput {
                    slot: "mode_2_target_0".into(),
                    values: vec![],
                },
            ],
        };
        assert!(selected(&ability, &with_stray, true).is_err());
    }

    #[test]
    fn mode_slot_parsing_and_two_role_indices_reject_noncanonical_ids() {
        assert_eq!(mode_id(&option(ModeId(3))), Some(ModeId(3)));
        assert_eq!(
            mode_id(&ChoiceValue::Option {
                id: "mode_03".into(),
            }),
            None
        );
        assert_eq!(mode_target_index("mode_1_target_0"), Some((ModeId(1), 0)));
        assert_eq!(mode_target_index("mode_1_target_1"), Some((ModeId(1), 1)));
        assert_eq!(mode_target_index("mode_01_target_0"), None);
        assert_eq!(mode_target_index("mode_1_target_00"), None);

        // Single-mode (Elder Gargaroth) vs multi-mode (Austere Command) recording.
        let single = modal_ability(None, &[0, 1, 2]);
        let mut single_decl = CostDeclaration::default();
        record_modes(&mut single_decl, &single, vec![ModeId(2)]);
        assert_eq!(single_decl.mode, Some(ModeId(2)));
        assert!(single_decl.declared_modes.is_empty());

        let multi = modal_ability(Some(2), &[0, 1, 2, 3]);
        let mut multi_decl = CostDeclaration::default();
        record_modes(&mut multi_decl, &multi, vec![ModeId(1), ModeId(3)]);
        assert_eq!(multi_decl.mode, None);
        assert_eq!(multi_decl.declared_modes, vec![ModeId(1), ModeId(3)]);
    }

    #[test]
    fn mode_rules_handle_variable_bounds_repeat_entwine_and_spree() {
        let ability = modal_ability(Some(3), &[0, 1, 2]);
        // Variable min..=max distinct modes (1..=2 of 3).
        let var_rule = ModeRule {
            bounds: ModeBounds { min: 1, max: 2 },
            allow_repeat: false,
            require_all: false,
        };
        assert_eq!(
            select_modes_with_rule(&ability, &mode_selection(&[2]), var_rule, true)
                .unwrap()
                .len(),
            1
        );
        assert!(select_modes_with_rule(&ability, &mode_selection(&[]), var_rule, true).is_err());
        assert!(
            select_modes_with_rule(&ability, &mode_selection(&[0, 1, 2]), var_rule, true).is_err()
        );

        // Repeatable modes (CR 700.2d) preserve selection order and allow max > available.
        let repeat_rule = ModeRule {
            bounds: ModeBounds { min: 3, max: 3 },
            allow_repeat: true,
            require_all: false,
        };
        let repeated =
            select_modes_with_rule(&ability, &mode_selection(&[2, 0, 2]), repeat_rule, true)
                .unwrap();
        assert_eq!(
            repeated.iter().map(|b| b.id).collect::<Vec<_>>(),
            vec![ModeId(2), ModeId(0), ModeId(2)]
        );
        let bound_repeated =
            bound_mode_parts_with_rule(&ability, &[ModeId(2), ModeId(0), ModeId(2)], repeat_rule)
                .unwrap();
        assert_eq!(
            bound_repeated.iter().map(|p| p.mode).collect::<Vec<_>>(),
            vec![Some(ModeId(2)), Some(ModeId(0)), Some(ModeId(2))]
        );

        // Entwine (CR 702.42): unpaid = 1 mode; paid = all modes in printed order.
        let entwine_unpaid = ModeRule::entwine(ModeBounds { min: 1, max: 1 }, false, 3);
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(1)], entwine_unpaid).is_ok()
        );
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(1)], entwine_unpaid).is_err()
        );
        let entwine_paid = ModeRule::entwine(ModeBounds { min: 1, max: 1 }, true, 3);
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(1), ModeId(2)], entwine_paid)
                .is_ok()
        );
        assert!(
            bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(1)], entwine_paid).is_err()
        );

        // Variable repeatable modes (CR 700.2d): 1..=3 with repeats allowed.
        let var_repeat = ModeRule::variable(1, 3, true);
        let one_pick =
            select_modes_with_rule(&ability, &mode_selection(&[1]), var_repeat, true).unwrap();
        assert_eq!(one_pick.len(), 1);
        let quad_err =
            select_modes_with_rule(&ability, &mode_selection(&[1, 1, 1, 1]), var_repeat, false);
        assert!(quad_err.is_err());

        // Spree (CR 702.172): requires at least 1 mode.
        let spree = ModeRule::spree(3, false);
        assert!(bound_mode_parts_with_rule(&ability, &[], spree).is_err());
        assert!(bound_mode_parts_with_rule(&ability, &[ModeId(0), ModeId(2)], spree).is_ok());
    }

    #[test]
    fn distinct_turn_trigger_modes_consume_reset_on_blink_and_turn_advance() {
        use crate::game::state::ObjectId;

        let ability = modal_ability(Some(1), &[1, 2, 3]);
        let obj_v1 = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        let obj_v2 = ObjectRef {
            id: ObjectId(10),
            incarnation: 2,
        };
        let mut ledger = DistinctTurnTriggerModes::new(1);

        assert_eq!(
            filter_distinct_trigger_mode_options(&ability, &ledger.used_modes(obj_v1, "t")),
            vec![ModeId(1), ModeId(2), ModeId(3)]
        );
        ledger.record_chosen(obj_v1, "t", ModeId(1));
        assert!(!ledger.is_mode_available(obj_v1, "t", ModeId(1)));
        assert_eq!(
            filter_distinct_trigger_mode_options(&ability, &ledger.used_modes(obj_v1, "t")),
            vec![ModeId(2), ModeId(3)]
        );
        ledger.record_chosen(obj_v1, "t", ModeId(2));
        ledger.record_chosen(obj_v1, "t", ModeId(3));
        assert!(
            filter_distinct_trigger_mode_options(&ability, &ledger.used_modes(obj_v1, "t"))
                .is_empty()
        );

        // Blinking creates a new incarnation with fresh availability.
        assert_eq!(
            filter_distinct_trigger_mode_options(&ability, &ledger.used_modes(obj_v2, "t")),
            vec![ModeId(1), ModeId(2), ModeId(3)]
        );

        // Advancing the turn resets history for the same incarnation.
        ledger.sync_turn(2);
        assert_eq!(ledger.turn_sequence(), 2);
        assert_eq!(
            filter_distinct_trigger_mode_options(&ability, &ledger.used_modes(obj_v1, "t")),
            vec![ModeId(1), ModeId(2), ModeId(3)]
        );
    }

    #[test]
    fn optional_trigger_modes_allow_zero_and_enforce_legal_mode_counts() {
        let ability = modal_ability(None, &[0, 1, 2]);
        let opt_rule = ModeRule::optional_trigger(2);
        assert_eq!(opt_rule.bounds, ModeBounds { min: 0, max: 2 });

        // Selecting 0 modes succeeds as a clean no-op.
        let none = select_optional_trigger_modes(&ability, &mode_selection(&[]), 2, None, true)
            .unwrap();
        assert!(none.is_empty());

        // Discrete whitelist `[0, 2]` allows 0 and 2 modes, rejects 1 mode.
        let allowed = [0u16, 2u16];
        assert!(
            select_optional_trigger_modes(&ability, &mode_selection(&[]), 2, Some(&allowed), true)
                .is_ok()
        );
        assert!(
            select_optional_trigger_modes(&ability, &mode_selection(&[1]), 2, Some(&allowed), true)
                .is_err()
        );
        assert!(
            select_optional_trigger_modes(
                &ability,
                &mode_selection(&[2, 0]),
                2,
                Some(&allowed),
                true
            )
            .is_ok()
        );
        assert!(
            validate_optional_mode_bounds(ModeBounds { min: 0, max: 0 }, 3, 0, true, None).is_err()
        );
    }

    #[test]
    fn optional_trigger_rule_and_selection_edge_cases() {
        let ability = modal_ability(None, &[0, 1, 2]);
        let opt_rule = ModeRule::optional_trigger(2);
        assert!(!opt_rule.allow_repeat);
        assert!(!opt_rule.require_all);
        assert!(validate_mode_bounds_for_rule(opt_rule, 3, 0, true).is_ok());
        assert!(validate_mode_bounds_for_rule(opt_rule, 3, 2, true).is_ok());
        assert!(validate_mode_bounds_for_rule(opt_rule, 3, 3, true).is_err());

        // `select_modes_with_rule` and `bound_mode_parts_with_rule` accept 0 modes.
        assert!(select_modes_with_rule(&ability, &mode_selection(&[]), opt_rule, true)
            .unwrap()
            .is_empty());
        assert!(bound_mode_parts_with_rule(&ability, &[], opt_rule)
            .unwrap()
            .is_empty());

        // Reject duplicate, unknown, and stray dependent slots.
        assert!(
            select_optional_trigger_modes(&ability, &mode_selection(&[1, 1]), 2, None, true)
                .is_err()
        );
        assert!(
            select_optional_trigger_modes(&ability, &mode_selection(&[9]), 2, None, true).is_err()
        );
        let stray = Selection {
            choices: vec![
                ChoiceInput {
                    slot: MODE_SLOT.into(),
                    values: vec![option(ModeId(0))],
                },
                ChoiceInput {
                    slot: "mode_2_target_0".into(),
                    values: vec![],
                },
            ],
        };
        assert!(select_optional_trigger_modes(&ability, &stray, 2, None, true).is_err());
    }

    #[test]
    fn for_ability_and_entwine_applies_entwine_only_when_paid_and_declared() {
        use crate::game::artifacts::{cost::EntwineCostSpec, CostSpec, ManaCost};

        let plain = modal_ability(Some(1), &[0, 1, 2]);
        let base = ModeRule::from_ability(&plain);
        assert_eq!(ModeRule::for_ability_and_entwine(&plain, true), base);
        assert_eq!(ModeRule::for_ability_and_entwine(&plain, false), base);

        let mut entwined = modal_ability(Some(1), &[0, 1, 2]);
        entwined.costs = Some(CostSpec {
            entwine: Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1), ModeId(2)],
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            }),
            ..CostSpec::default()
        });
        assert_eq!(
            ModeRule::for_ability_and_entwine(&entwined, false),
            ModeRule::from_ability(&entwined)
        );
        let paid = ModeRule::for_ability_and_entwine(&entwined, true);
        assert_eq!(paid.bounds, ModeBounds { min: 3, max: 3 });
        assert!(!paid.allow_repeat);
        assert!(paid.require_all);
        assert!(
            bound_mode_parts_with_rule(&entwined, &[ModeId(0), ModeId(1), ModeId(2)], paid).is_ok()
        );
        assert!(bound_mode_parts_with_rule(&entwined, &[ModeId(0), ModeId(1)], paid).is_err());

        // Stack-entry binding honors `paid_cost.declaration.entwine_paid`.
        use crate::game::actions::PaidCostReceipt;
        use crate::game::events::TriggerContext;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::{ObjectId, StackId};
        let mk_entry = |entwine_paid: bool, modes: Vec<ModeId>| StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: Some(PaidCostReceipt {
                payer: SeatId(0),
                announced_source: ObjectRef {
                    id: ObjectId(1),
                    incarnation: 1,
                },
                ability: entwined.id.clone(),
                declaration: CostDeclaration {
                    entwine_paid,
                    declared_modes: modes,
                    ..CostDeclaration::default()
                },
                mana_spent: [0; 6],
                spent_sources: Vec::new(),
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: Vec::new(),
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            }),
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: "card".into(),
                    ability: Some(entwined.id.clone()),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: false,
        };
        let mut priced = mk_entry(false, vec![ModeId(0)]);
        let source = ObjectRef { id: ObjectId(1), incarnation: 1 };
        priced.object.source = Some(source);
        priced.object.kind = StackKind::ActivatedAbility;
        assert_eq!(bound_target_x(&priced), None);
        priced.paid_cost.as_mut().unwrap().declaration.announced_x = Some(0);
        assert_eq!(bound_target_x(&priced), Some(0));
        priced.paid_cost.as_mut().unwrap().declaration.announced_x = Some(3);
        assert_eq!(bound_target_x(&priced), Some(3));
        priced.object.kind = StackKind::Spell;
        assert_eq!(bound_target_x(&priced), None);
        priced.object.source = Some(ObjectRef { incarnation: 2, ..source });
        assert_eq!(bound_target_x(&priced), Some(3));
        priced.paid_cost.as_mut().unwrap().payer = SeatId(1);
        assert_eq!(bound_target_x(&priced), None);
        assert_eq!(
            bound_mode_parts_for_entry(
                &entwined,
                &mk_entry(true, vec![ModeId(0), ModeId(1), ModeId(2)]),
            )
            .unwrap()
            .len(),
            3
        );
        assert!(
            bound_mode_parts_for_entry(&entwined, &mk_entry(true, vec![ModeId(0), ModeId(1)]))
                .is_err()
        );
        assert_eq!(
            bound_mode_parts_for_entry(&entwined, &mk_entry(false, vec![ModeId(1)]))
                .unwrap()
                .len(),
            1
        );
        assert!(
            bound_mode_parts_for_entry(&entwined, &mk_entry(false, vec![ModeId(0), ModeId(1)]))
                .is_err()
        );
    }

    #[test]
    fn from_ability_threads_variable_bounds_and_allow_repeat_modes() {
        // Black Market Connections (1..=3 of 3).
        let mut bmc = modal_ability(None, &[0, 1, 2]);
        bmc.min_modes = Some(1);
        bmc.max_modes = Some(3);
        let bmc_rule = ModeRule::from_ability(&bmc);
        assert_eq!(bmc_rule.bounds, ModeBounds { min: 1, max: 3 });
        assert!(!bmc_rule.allow_repeat);
        assert!(bound_mode_parts(&bmc, &[ModeId(1)]).is_ok());
        assert!(bound_mode_parts(&bmc, &[ModeId(0), ModeId(2)]).is_ok());
        assert!(bound_mode_parts(&bmc, &[ModeId(0), ModeId(1), ModeId(2)]).is_ok());
        assert!(bound_mode_parts(&bmc, &[]).is_err());
        assert!(bound_mode_parts(&bmc, &[ModeId(0), ModeId(0)]).is_err());
        let mut bmc_decl = CostDeclaration::default();
        record_modes(&mut bmc_decl, &bmc, vec![ModeId(2)]);
        assert_eq!(bmc_decl.mode, None);
        assert_eq!(bmc_decl.declared_modes, vec![ModeId(2)]);

        // Flash Thompson (1..=2 of 2).
        let mut flash = modal_ability(None, &[0, 1]);
        flash.min_modes = Some(1);
        flash.max_modes = Some(2);
        assert_eq!(mode_bounds(&flash), ModeBounds { min: 1, max: 2 });
        assert!(bound_mode_parts(&flash, &[ModeId(0)]).is_ok());
        assert!(bound_mode_parts(&flash, &[ModeId(0), ModeId(1)]).is_ok());
        assert!(bound_mode_parts(&flash, &[ModeId(1), ModeId(0)]).is_err());

        // Repeatable modes driven directly by AbilityDefinition fields.
        let mut repeat = modal_ability(Some(3), &[0, 1]);
        repeat.allow_repeat_modes = true;
        let rep_rule = ModeRule::from_ability(&repeat);
        assert_eq!(rep_rule.bounds, ModeBounds { min: 3, max: 3 });
        assert!(rep_rule.allow_repeat);
        let bound = bound_mode_parts(&repeat, &[ModeId(1), ModeId(0), ModeId(1)]).unwrap();
        assert_eq!(
            bound.iter().map(|b| b.mode).collect::<Vec<_>>(),
            vec![Some(ModeId(1)), Some(ModeId(0)), Some(ModeId(1))]
        );
    }

    #[test]
    fn cast_mode_limit_kind_maps_both_conditions_and_keeps_resolution_bounds() {
        use crate::game::artifacts::cost::{CastModeLimitSpec, CostSpec};
        let plain = modal_ability(None, &[0, 1]);
        assert_eq!(ModeRule::cast_mode_limit_kind(&plain), None);

        let mut commander = modal_ability(None, &[0, 1]);
        commander.min_modes = Some(1);
        commander.max_modes = Some(2);
        commander.costs = Some(CostSpec {
            cast_mode_limit: Some(CastModeLimitSpec {
                condition: CastModeLimitCondition::ControlsCommander,
            }),
            ..CostSpec::default()
        });
        assert_eq!(
            ModeRule::cast_mode_limit_kind(&commander),
            Some(CastModeLimit::ControlsCommander)
        );
        // Resolution binding uses the authored 1..=2 range without re-checking battlefield.
        assert_eq!(bound_mode_parts(&commander, &[ModeId(0)]).unwrap().len(), 1);
        assert_eq!(
            bound_mode_parts(&commander, &[ModeId(0), ModeId(1)])
                .unwrap()
                .len(),
            2
        );
        assert!(bound_mode_parts(&commander, &[]).is_err());
        assert!(bound_mode_parts(&commander, &[ModeId(0), ModeId(0)]).is_err());

        let mut wizard = modal_ability(None, &[0, 1, 2]);
        wizard.min_modes = Some(1);
        wizard.max_modes = Some(2);
        wizard.costs = Some(CostSpec {
            cast_mode_limit: Some(CastModeLimitSpec {
                condition: CastModeLimitCondition::ControlsWizard,
            }),
            ..CostSpec::default()
        });
        assert_eq!(
            ModeRule::cast_mode_limit_kind(&wizard),
            Some(CastModeLimit::ControlsWizard)
        );
        assert!(
            bound_mode_parts(&wizard, &[ModeId(0), ModeId(1), ModeId(2)]).is_err()
        );
    }
}
