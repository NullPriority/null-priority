//! Exact recipient sets and single-target resolution modifiers.

use super::{amounts, bindings, cause, effect_error, invalid_artifact, invalid_state};
use crate::game::artifacts::quantity::{
    AmountExpr, ObjectRead, QuantityModifier, QueryReduction,
};
use crate::game::artifacts::{CardType, Catalog, CounterKind, Keyword, ObjectPredicate};
use crate::game::attachments::{self, AttachmentPurpose};
use crate::game::events::{self, CounterDirection, EventId, EventKind, ResolvedCounterLeg};
use crate::game::layers::{self, CharacteristicRead, LayerStep, MatchContext, Modifier};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{AttachmentTarget, ObjectRef, State, Zone};
use crate::game::wire::Error;

pub(super) fn growth_of_turned_face_up_creature(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    power: i32,
    toughness: i32,
) -> Result<bool, Error> {
    let events::TriggerContext::TurnedFaceUp { event, permanent } = entry.trigger_context else {
        return Err(invalid_state("growth requires the committed face-up occurrence"));
    };
    if !matches!(events::event_at(state, event).map(|row| &row.kind),
        Some(EventKind::TurnedFaceUp { permanent: source, controller, facts, .. })
            if *source == permanent && *controller == entry.object.controller
                && facts.has_type(CardType::Creature))
    {
        return Err(invalid_state("growth has a mismatched face-up receipt"));
    }
    if !state.object(permanent).is_ok_and(|object| object.zone == Zone::Battlefield && !object.phased_out)
        || !layers::current_characteristics(state, catalog, permanent)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
    {
        return Ok(false);
    }
    layers::add_until_end_of_turn(state, catalog, permanent, Modifier { power, toughness, ..Default::default() })?;
    Ok(true)
}

/// Metadata for a continuous modifier batch registered until end of turn.
#[derive(Clone, Debug, Eq, PartialEq)]
#[allow(dead_code)]
pub(super) struct RegisteredModifierBatch {
    pub(super) recipients: Vec<ObjectRef>,
    pub(super) applied_turn: u64,
    pub(super) timestamp: Option<u64>,
    pub(super) layers: Vec<LayerStep>,
}

fn modifier_layer_steps(modifier: &Modifier) -> Vec<LayerStep> {
    let mut steps = Vec::new();
    if !modifier.keywords.is_empty()
        || !modifier.remove_keywords.is_empty()
        || !modifier.protection.is_empty()
        || !modifier.granted_abilities.is_empty()
    {
        // CR 613.1f: Layer 6 ability grants and removals.
        steps.push(LayerStep::Ability);
    }
    if modifier.power != 0 || modifier.toughness != 0 {
        // CR 613.4c: Layer 7c power/toughness modifications.
        steps.push(LayerStep::PowerToughnessModify);
    }
    steps
}

fn resolve_amount_delta(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
) -> Result<i32, Error> {
    let magnitude = match amount {
        AmountExpr::PublicQuery {
            quantity,
            read: ObjectRead::Current,
        } if matches!(quantity.reduction, QueryReduction::Maximum(_)) => {
            amounts::snapshot_maximum_stat(state, catalog, entry, quantity)?.magnitude
        }
        _ => amounts::magnitude(state, catalog, entry, amount)?,
    };
    i32::try_from(magnitude)
        .map_err(|_| invalid_state("dynamic modifier amount exceeds i32 range"))
}

enum EotPayload<'a> {
    Fixed(&'a Modifier),
    Quantity {
        quantity: &'a QuantityModifier,
        keywords: &'a [Keyword],
    },
}

fn context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

fn target_matches_condition(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    condition: Option<&ObjectPredicate>,
) -> Result<bool, Error> {
    let Some(predicate) = condition else {
        return Ok(true);
    };
    let Ok(card) = state.object(target) else {
        return Ok(false);
    };
    let Some(facts) = layers::current_characteristics(state, catalog, target)? else {
        return Ok(false);
    };
    Ok(layers::matches_with_state(state, catalog, card, &facts, predicate, context(entry)))
}

fn register_eot_modifiers(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipients: &[ObjectRef],
    payload: EotPayload<'_>,
) -> Result<Option<RegisteredModifierBatch>, Error> {
    if recipients.is_empty() {
        return Ok(None);
    }
    match payload {
        EotPayload::Fixed(modifier) => {
            let before_timestamp = state.timestamp();
            let applied_turn = state.turn_sequence();
            layers::add_until_end_of_turn_set(state, catalog, recipients, modifier.clone())?;
            let timestamp = (state.timestamp() != before_timestamp).then_some(state.timestamp());
            Ok(Some(RegisteredModifierBatch {
                recipients: recipients.to_vec(),
                applied_turn,
                timestamp,
                layers: modifier_layer_steps(modifier),
            }))
        }
        EotPayload::Quantity { quantity, keywords } => {
            if !keywords_unique(keywords) {
                return Err(invalid_artifact("duplicate keywords in temporary modifier"));
            }
            let Some((power, toughness)) =
                layers::quantity_stat_deltas(state, catalog, quantity, context(entry))?
            else {
                return Ok(None);
            };
            let modifier = Modifier {
                granted_abilities: Vec::new(),
                power,
                toughness,
                keywords: keywords.to_vec(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(None);
            }
            let before_timestamp = state.timestamp();
            let applied_turn = state.turn_sequence();
            layers::add_until_end_of_turn_set(state, catalog, recipients, modifier.clone())?;
            let timestamp = (state.timestamp() != before_timestamp).then_some(state.timestamp());
            Ok(Some(RegisteredModifierBatch {
                recipients: recipients.to_vec(),
                applied_turn,
                timestamp,
                layers: modifier_layer_steps(&modifier),
            }))
        }
    }
}

fn apply_eot_modifiers(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipients: &[ObjectRef],
    payload: EotPayload<'_>,
) -> Result<bool, Error> {
    Ok(register_eot_modifiers(state, catalog, entry, recipients, payload)?.is_some())
}

/// CR 701.10: each doubling is its own until-end-of-turn power modifier.
pub(super) fn double_target_power_by_announced_x(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(target) = bindings::legal_target_object(state, catalog, entry, 0)? else {
        return Ok(false);
    };
    let announced = bindings::paid_announced_x(state, catalog, entry)?;
    let mut changed = false;
    for _ in 0..announced {
        let power = layers::current_characteristics(state, catalog, target)?
            .and_then(|facts| facts.power)
            .ok_or_else(|| invalid_state("doubling target creature lacks current power"))?;
        if power == 0 {
            break;
        }
        changed |= modify_target(state, catalog, entry, target, &Modifier {
            power,
            ..Modifier::default()
        }, None)?;
    }
    Ok(changed)
}

pub(super) fn modify_target(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    modifier: &Modifier,
    condition: Option<&ObjectPredicate>,
) -> Result<bool, Error> {
    if !target_matches_condition(state, catalog, entry, target, condition)? {
        return Ok(false);
    }
    apply_eot_modifiers(state, catalog, entry, &[target], EotPayload::Fixed(modifier))
}

#[allow(dead_code)]
pub(super) fn modify_target_quantity(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    quantity: &QuantityModifier,
    keywords: &[Keyword],
    condition: Option<&ObjectPredicate>,
) -> Result<bool, Error> {
    if !target_matches_condition(state, catalog, entry, target, condition)? {
        return Ok(false);
    }
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &[target],
        EotPayload::Quantity { quantity, keywords },
    )
}

pub(super) fn keywords_unique(keywords: &[Keyword]) -> bool {
    keywords
        .iter()
        .enumerate()
        .all(|(index, keyword)| !keywords[..index].contains(keyword))
}

pub(super) fn modify_source(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    modifier: &Modifier,
) -> Result<bool, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    apply_eot_modifiers(state, catalog, entry, &[source], EotPayload::Fixed(modifier))
}

/// Compute the signed Layer 7c delta for multiplying a single effective stat by
/// `factor` (CR 107.1b, CR 613.4c). Missing stats default to `0` (CR 107.2).
/// Negative effective stats are multiplied without flooring (e.g. `-2` doubled
/// yields `-4`, delta `-2`).
fn multiply_stat_delta(stat: Option<i32>, factor: u32) -> Result<i32, Error> {
    let base = stat.unwrap_or(0);
    let factor = i32::try_from(factor)
        .map_err(|_| invalid_state("stat multiplier factor exceeds i32 range"))?;
    let total = base
        .checked_mul(factor)
        .ok_or_else(|| invalid_state("stat multiplier result overflows i32"))?;
    total
        .checked_sub(base)
        .ok_or_else(|| invalid_state("stat multiplier delta overflows i32"))
}

fn resolve_event_permanent_object(entry: &StackEntry) -> Result<ObjectRef, Error> {
    match &entry.trigger_context {
        events::TriggerContext::Attack { attacker, .. } => Ok(*attacker),
        events::TriggerContext::Entry { permanent } => Ok(*permanent),
        events::TriggerContext::SubscribedZone { subject, .. } => Ok(*subject),
        _ => Err(invalid_state(
            "stat multiplier event_permanent target requires an attack or entry trigger context",
        )),
    }
}

/// Execute `Operation::MultiplyStats` (CR 107.1b, CR 611.2c, CR 613.4c).
///
/// Reads each eligible creature's current signed effective power/toughness at
/// resolution, groups recipients by exact `(power_delta, toughness_delta)`, and
/// registers fixed Layer 7c (plus optional Layer 6 keyword) until-end-of-turn
/// continuous modifiers so repeated doublings apply independently and later
/// characteristic changes do not retroactively alter the delta.
#[allow(clippy::too_many_arguments)]
pub(super) fn multiply_stats(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: &crate::game::artifacts::instruction::MultiplyStatsTarget,
    stat: crate::game::artifacts::instruction::MultipliedStat,
    factor: u32,
    keywords: &[Keyword],
    bound_target: Option<ObjectRef>,
) -> Result<bool, Error> {
    use crate::game::artifacts::instruction::{MultipliedStat, MultiplyStatsTarget};

    if factor < 2 {
        return Err(invalid_artifact("multiply_stats requires factor >= 2"));
    }
    if !keywords_unique(keywords) {
        return Err(invalid_artifact("duplicate keyword in multiply_stats"));
    }
    let candidates: Vec<ObjectRef> = match target {
        MultiplyStatsTarget::Source => bindings::live_battlefield_source(state, entry)
            .into_iter()
            .collect(),
        MultiplyStatsTarget::Target { .. } => bound_target.into_iter().collect(),
        MultiplyStatsTarget::EventPermanent => vec![resolve_event_permanent_object(entry)?],
        MultiplyStatsTarget::SourceAttachment {
            relation: _,
            required_types,
            required_color,
        } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(false);
            };
            super::attached_permanent::resolve_attached_permanent(
                state,
                catalog,
                source,
                required_types,
                *required_color,
            )?
            .into_iter()
            .collect()
        }
        MultiplyStatsTarget::Predicate {
            predicate,
            exclude_source,
        } => {
            let matched = layers::select_battlefield(state, catalog, predicate, context(entry))?;
            if *exclude_source {
                matched
                    .into_iter()
                    .filter(|obj| entry.object.source.is_none_or(|src| src.id != obj.id))
                    .collect()
            } else {
                matched
            }
        }
    };
    if candidates.is_empty() {
        return Ok(false);
    }

    let mut groups: std::collections::BTreeMap<(i32, i32), Vec<ObjectRef>> =
        std::collections::BTreeMap::new();
    for obj in candidates {
        if !state
            .object(obj)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
        {
            continue;
        }
        let Some(facts) = layers::current_characteristics(state, catalog, obj)? else {
            continue;
        };
        if !facts.has_type(CardType::Creature) {
            continue;
        }
        let power_delta = match stat {
            MultipliedStat::Power | MultipliedStat::PowerAndToughness => {
                multiply_stat_delta(facts.power, factor)?
            }
            MultipliedStat::Toughness => 0,
        };
        let toughness_delta = match stat {
            MultipliedStat::Toughness | MultipliedStat::PowerAndToughness => {
                multiply_stat_delta(facts.toughness, factor)?
            }
            MultipliedStat::Power => 0,
        };
        groups
            .entry((power_delta, toughness_delta))
            .or_default()
            .push(obj);
    }

    let mut changed = false;
    for ((power, toughness), recipients) in groups {
        let modifier = Modifier {
            granted_abilities: Vec::new(),
            power,
            toughness,
            keywords: keywords.to_vec(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        if modifier.is_empty() {
            continue;
        }
        layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier)?;
        changed = true;
    }
    Ok(changed)
}

/// Apply `modifier` until end of turn strictly to the entering permanent's exact
/// incarnation carried in `entry.trigger_context` (CR 400.7, CR 611.2c, CR 613).
///
/// Never defaults to the source permanent or target slot 0. Returns `Ok(false)`
/// when the entering object has left the battlefield or phased out.
pub(super) fn modify_power_cost_permanent(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,
) -> Result<bool, Error> {
    let events::TriggerContext::Tap { event } = entry.trigger_context else {
        return Err(invalid_state("power cost modifier requires its actual contributor tap"));
    };
    let Some(receipt) = events::event_at(state, event) else {
        return Err(invalid_state("power cost contributor receipt is absent"));
    };
    let EventKind::TapChanged { before, cause: events::CommittedTapCause::PowerCost { permanent, .. },
        tapped: true, payment: Some(payment) } = &receipt.kind else {
        return Err(invalid_state("power cost modifier requires a committed selected tap"));
    };
    if entry.object.source != Some(before.reference) || payment.payer != before.controller
        || payment.slot != crate::game::artifacts::cost::CostSlotId::SOURCE
    {
        return Err(invalid_state("power cost modifier changed its paid source"));
    }
    if !state.object(*permanent).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        return Ok(false);
    }
    apply_eot_modifiers(state, catalog, entry, &[*permanent], EotPayload::Fixed(modifier))
}

pub(super) fn modify_bound_entry_object(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    modifier: &Modifier,
) -> Result<bool, Error> {
    if !modifier.is_valid() {
        return Err(invalid_artifact("invalid bound entry object modifier"));
    }
    let entrant = match &entry.trigger_context {
        events::TriggerContext::Entry { permanent } => *permanent,
        events::TriggerContext::SubscribedZone { subject, event } => {
            match events::event_at(state, *event).map(|row| &row.kind) {
                Some(EventKind::ZoneChanged {
                    destination: Zone::Battlefield,
                    to: Some(arrival),
                    ..
                }) if *arrival == *subject => *subject,
                _ => {
                    return Err(invalid_state(
                        "bound entry object modifier requires a battlefield entry event",
                    ));
                }
            }
        }
        _ => {
            return Err(invalid_state(
                "bound entry object modifier requires an entry trigger context",
            ));
        }
    };
    if modifier.is_empty()
        || !state
            .object(entrant)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    {
        return Ok(false);
    }
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &[entrant],
        EotPayload::Fixed(modifier),
    )
}

pub(super) fn modify_counted_attacker(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: crate::game::artifacts::instruction::AttackerCount,
) -> Result<bool, Error> {
    use crate::game::artifacts::instruction::AttackerCount;
    use super::kinship::CreatureTypeSnapshot;
    let events::TriggerContext::Attack { attacker, .. } = entry.trigger_context else {
        return Err(invalid_state("creature count requires the declared attacker"));
    };
    let Some(subject) = layers::current_characteristics(state, catalog, attacker)?
        .filter(|facts| facts.zone == Zone::Battlefield) else {
        return Ok(false);
    };
    let types = CreatureTypeSnapshot::from_subtypes(&subject.subtypes, subject.all_creature_types);
    let mut other = 0i32;
    for card in state.battlefield() {
        let candidate = card.reference();
        if candidate == attacker || card.phased_out { continue; }
        let Some(facts) = layers::current_characteristics(state, catalog, candidate)? else { continue; };
        if !facts.has_type(CardType::Creature) { continue; }
        let matches = match count {
            AttackerCount::OtherControlledCreatures => facts.controller == entry.object.controller,
            AttackerCount::OtherAttackersSharingCreatureType => state.combat.is_attacking(candidate)
                && types.shares_creature_type_with(&CreatureTypeSnapshot::from_subtypes(
                    &facts.subtypes, facts.all_creature_types,
                )),
        };
        if matches {
            other = other.checked_add(1).ok_or_else(|| invalid_state("attacker count overflow"))?;
        }
    }
    let toughness = if count == AttackerCount::OtherControlledCreatures { other } else { 0 };
    modify_bound_attacker_dynamic(state, catalog, entry,
        &AmountExpr::Fixed(other), &AmountExpr::Fixed(toughness), &[])
}

/// Resolve dynamic `AmountExpr` stat deltas and apply them with `keywords` until
/// end of turn strictly to the attacking creature carried in
/// `events::TriggerContext::Attack` (CR 107.1a, CR 611.2c, CR 613).
///
/// Never defaults to the source permanent or target slot 0. Returns `Ok(false)`
/// when the attacker has left the battlefield, phased out, or the resolved
/// modifier is empty.
pub(super) fn modify_bound_attacker_dynamic(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    power_amount: &AmountExpr,
    toughness_amount: &AmountExpr,
    keywords: &[Keyword],
) -> Result<bool, Error> {
    if !keywords_unique(keywords) {
        return Err(invalid_artifact(
            "duplicate keywords in dynamic bound attacker modifier",
        ));
    }
    let events::TriggerContext::Attack { attacker, .. } = entry.trigger_context else {
        return Err(invalid_state(
            "dynamic bound attacker modifier requires an attack trigger context",
        ));
    };
    if !state
        .object(attacker)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    {
        return Ok(false);
    }
    let power = amounts::signed_value(state, catalog, entry, power_amount)?;
    let toughness = if toughness_amount == power_amount {
        power
    } else {
        amounts::signed_value(state, catalog, entry, toughness_amount)?
    };
    let modifier = Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords: keywords.to_vec(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    };
    if modifier.is_empty() {
        return Ok(false);
    }
    if !modifier.is_valid() {
        return Err(invalid_artifact("invalid dynamic bound attacker modifier"));
    }
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &[attacker],
        EotPayload::Fixed(&modifier),
    )
}

#[allow(dead_code)]
pub(super) fn modify_source_quantity(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    quantity: &QuantityModifier,
    keywords: &[Keyword],
) -> Result<bool, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &[source],
        EotPayload::Quantity { quantity, keywords },
    )
}

/// Execute `apply_source_characteristics_until_end_of_turn` (CR 611.2c, CR 613),
/// registering a continuous until-EOT modifier on the live battlefield source with
/// its exact timestamp and affected CR 613 layer steps.
///
/// Validates `modifier` upfront even when the source has left play. Returns `Ok(None)`
/// if the source is no longer a live battlefield permanent.
#[allow(dead_code)]
pub(super) fn apply_source_characteristics_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    modifier: &Modifier,
) -> Result<Option<RegisteredModifierBatch>, Error> {
    if !modifier.is_valid() {
        return Err(invalid_artifact("invalid source characteristic modifier"));
    }
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(None);
    };
    register_eot_modifiers(state, catalog, entry, &[source], EotPayload::Fixed(modifier))
}

pub(super) fn modify_selection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    modifier: &Modifier,
) -> Result<bool, Error> {
    let recipients = if predicate.controller_seat == Some(crate::game::artifacts::ControllerSeatBinding::DefendingPlayer) {
        bindings::defending_creature_selection(state, catalog, entry, predicate)?
    } else {
        layers::select_battlefield(state, catalog, predicate, context(entry))?
    };
    apply_eot_modifiers(state, catalog, entry, &recipients, EotPayload::Fixed(modifier))
}

/// Execute `modify_all_matching_permanents_until_end_of_turn` for a fixed modifier
/// (CR 611.2c, CR 613), registering one continuous until-EOT batch across every
/// currently matching battlefield permanent with one shared timestamp and exact
/// CR 613 layer steps.
///
/// Validates `modifier` upfront even when no permanent matches. Returns `Ok(None)`
/// when the matching recipient set is empty.
#[allow(dead_code)]
pub(super) fn modify_all_matching_permanents_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    modifier: &Modifier,
) -> Result<Option<RegisteredModifierBatch>, Error> {
    if !modifier.is_valid() {
        return Err(invalid_artifact("invalid selection characteristic modifier"));
    }
    let recipients = layers::select_battlefield(state, catalog, predicate, context(entry))?;
    if recipients.is_empty() {
        return Ok(None);
    }
    register_eot_modifiers(
        state,
        catalog,
        entry,
        &recipients,
        EotPayload::Fixed(modifier),
    )
}

/// Execute `modify_all_matching_permanents_until_end_of_turn` for dynamic (paired
/// or asymmetric) `AmountExpr` operands (CR 611.2c, CR 613), registering one shared
/// continuous until-EOT batch with exact timestamp and CR 613 layer steps.
///
/// Returns `Ok(None)` when the resolved modifier is empty or no permanent matches.
#[allow(dead_code)]
pub(super) fn modify_all_matching_permanents_dynamic_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    power_amount: &AmountExpr,
    toughness_amount: &AmountExpr,
    keywords: &[Keyword],
) -> Result<Option<RegisteredModifierBatch>, Error> {
    if !keywords_unique(keywords) {
        return Err(invalid_artifact(
            "duplicate keywords in dynamic selection modifier",
        ));
    }
    let power = resolve_amount_delta(state, catalog, entry, power_amount)?;
    let toughness = if toughness_amount == power_amount {
        power
    } else {
        resolve_amount_delta(state, catalog, entry, toughness_amount)?
    };
    let modifier = Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords: keywords.to_vec(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    };
    if modifier.is_empty() {
        return Ok(None);
    }
    if !modifier.is_valid() {
        return Err(invalid_artifact("invalid dynamic selection modifier"));
    }
    let recipients = layers::select_battlefield(state, catalog, predicate, context(entry))?;
    if recipients.is_empty() {
        return Ok(None);
    }
    register_eot_modifiers(
        state,
        catalog,
        entry,
        &recipients,
        EotPayload::Fixed(&modifier),
    )
}

/// CR 608.2h. Tap the current enchanted object, or the object on the
/// authenticated departure receipt. Unattachment does not depend on a tap
/// event, and it affects the Equipment's outgoing edge, never the Aura's.
pub(super) fn tap_and_unattach_enchanted_equipment(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("missing Aura source"))?;
    let host = match state.object(source) {
        Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => {
            match card.attached_to {
                Some(AttachmentTarget::Object(object)) => Some(object),
                _ => None,
            }
        }
        _ => events::departure(state, source)
            .filter(|receipt| receipt.before.object == source && receipt.before.origin == Zone::Battlefield)
            .and_then(|receipt| receipt.attached_object_before_departure()),
    };
    let Some(host) = host else { return Ok(false) };
    let Ok(card) = state.object(host) else { return Ok(false) };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(false);
    }
    let changed = if card.tapped {
        false
    } else {
        !events::commit_ordinary_taps(
            state, catalog, &[host], true, events::CommittedTapCause::Effect,
        ).map_err(|error| effect_error(entry, error))?.is_empty()
    };
    if !layers::current_characteristics(state, catalog, host)?
        .is_some_and(|facts| is_live_equipment(&facts))
    {
        return Ok(changed);
    }
    let Some(link) = attachments::current_object_attachment(state, host)? else {
        return Ok(changed);
    };
    commit_equipment_detach(state, catalog, entry, link)
}

fn is_live_equipment(facts: &layers::CharacteristicFacts) -> bool {
    facts.zone == Zone::Battlefield
        && facts.has_type(CardType::Artifact)
        && !facts.has_type(CardType::Battle)
        && facts
            .subtypes
            .iter()
            .any(|name| name.eq_ignore_ascii_case("equipment"))
}

fn emit_attachment_event(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    kind: EventKind,
    source: ObjectRef,
    target_is_player: bool,
) -> Result<EventId, Error> {
    let event = match super::cause(entry) {
        Some(cause) => events::emit_caused(state, cause, kind),
        None => events::emit(state, kind),
    }
    .map_err(|error| effect_error(entry, error))?;
    events::discover_attachment_changed(state, catalog, event, source, target_is_player)
        .map_err(|error| effect_error(entry, error))?;
    Ok(event)
}

#[allow(dead_code)]
pub(super) fn modify_quantity_selection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    quantity: &QuantityModifier,
    keywords: &[Keyword],
) -> Result<bool, Error> {
    let recipients = layers::select_battlefield(state, catalog, predicate, context(entry))?;
    apply_eot_modifiers(
        state,
        catalog,
        entry,
        &recipients,
        EotPayload::Quantity { quantity, keywords },
    )
}

pub(super) fn attach_source(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
) -> Result<bool, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("equip resolution lost its source"))?;
    let requirements;
    let purpose = if entry.object.kind == StackKind::ActivatedAbility {
        let ability = super::resolution_ability(catalog, entry)?;
        requirements = super::instruction_target_bindings(catalog, ability, entry)?;
        let slot = entry
            .object
            .targets
            .iter()
            .position(|candidate| {
                matches!(candidate, crate::game::wire::Target::Object { object } if *object == target)
            })
            .ok_or_else(|| invalid_state("equip resolution lost its exact target role"))?;
        let requirement = requirements.get(slot).copied().ok_or_else(|| {
            invalid_state("equip resolution lost its authored target requirement")
        })?;
        if catalog.schema_version() >= 6
            && ability.is_some_and(crate::game::artifacts::validation::opponent_attachment_activation)
        {
            AttachmentPurpose::OpponentCreature {
                activator: entry.object.controller,
                requirement,
            }
        } else {
            AttachmentPurpose::Equip {
                activator: entry.object.controller,
                requirement,
            }
        }
    } else {
        AttachmentPurpose::Effect
    };
    attach_equipment(state, catalog, entry, source, target, purpose)
}

pub(super) fn grant_temporary_land_mana(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    grant: crate::game::artifacts::continuous::TemporaryLandMana,
) -> Result<super::EffectProgress, Error> {
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use crate::game::artifacts::continuous::GrantedAbility;
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::Spell
        || !entry.object.targets.is_empty()
    {
        return Err(invalid_state("temporary land mana lost its untargeted resolving spell"));
    }
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Land],
        ..Default::default()
    };
    let members = crate::game::layers::select_battlefield(
        state, catalog, &predicate, super::match_context(entry),
    )?;
    if members.is_empty() {
        return Ok(super::completed(false));
    }
    crate::game::layers::add_until_end_of_turn_set(
        state, catalog, &members, crate::game::layers::Modifier {
            granted_abilities: vec![GrantedAbility::TemporaryLandMana { grant }],
            ..Default::default()
        },
    )?;
    Ok(super::completed(true))
}

pub(super) fn attach_equipment(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    target: ObjectRef,
    purpose: AttachmentPurpose<'_>,
) -> Result<bool, Error> {
    let Some(prepared) =
        attachments::prepare_equipment_attachment(state, catalog, source, target, purpose)?
    else {
        return Ok(false);
    };
    state
        .attach_to_object_with_effect(prepared.source, prepared.recipient, prepared.effect)
        .map_err(|error| effect_error(entry, error))?;
    emit_attachment_event(
        state,
        catalog,
        entry,
        EventKind::AttachmentChanged {
            source: prepared.source,
            target: prepared.recipient,
            previous: prepared.previous,
        },
        prepared.source,
        false,
    )?;
    Ok(true)
}

/// Recheck both affected slots independently. A remaining legal target lets
/// the ability resolve, but cannot complete an illegal attachment pair.
pub(super) fn attach_target_equipment(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    to_source: bool,
) -> Result<bool, Error> {
    if entry.object.kind == StackKind::TriggeredAbility {
        if catalog.schema_version() < 6 || entry.paid_cost.is_some()
            || entry.triggered_target_groups.len() != if to_source { 1 } else { 2 }
        {
            return Err(invalid_state("invalid grouped Equipment trigger"));
        }
        // An omitted first group means slot zero can be the recipient. Require
        // every group before looking up flattened object operands.
        for id in 0..entry.triggered_target_groups.len() {
            match bindings::bound_target_group(entry, id as u16)? {
                [] => return Ok(false),
                [crate::game::wire::Target::Object { .. }] => {}
                _ => return Err(invalid_state("invalid Equipment target cardinality")),
            }
        }
    }
    if catalog.schema_version() < 6 || entry.object.targets.len() != if to_source { 1 } else { 2 } {
        return Err(invalid_state("invalid Equipment attachment frame"));
    }
    let Some(equipment) = bindings::legal_bound_object(state, catalog, entry, 0)? else {
        return Ok(false);
    };
    let recipient = if to_source {
        entry.object.source.ok_or_else(|| invalid_state("missing attachment source"))?
    } else {
        let Some(target) = bindings::legal_bound_object(state, catalog, entry, 1)? else {
            return Ok(false);
        };
        target
    };
    attach_equipment(state, catalog, entry, equipment, recipient, AttachmentPurpose::Effect)
}

/// The Equipment is the trigger's only target. The creature is the exact
/// arrival, including its incarnation, and need not still have the same
/// controller or creature subtype. The source need not still be present.
pub(super) fn attach_target_to_entry(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.object.source.is_none()
        || target != 0
        || entry.paid_cost.is_some()
        || entry.triggered_target_groups.len() != 1
    {
        return Err(invalid_state("invalid entry attachment declaration"));
    }
    let equipment = match bindings::bound_target_group(entry, u16::from(target))? {
        [] => return Ok(false),
        [crate::game::wire::Target::Object { object }] => *object,
        _ => return Err(invalid_state("expected up to one Equipment target")),
    };
    let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid_state("entry attachment lost its arrival context"));
    };
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        || !matches!(
            events::event_at(state, event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged {
                origin, destination: Zone::Battlefield, to: Some(arrival), entry: Some(facts), ..
            }) if *origin != Zone::Battlefield && *arrival == subject && facts.reference == subject
        )
    {
        return Err(invalid_state("entry attachment differs from its committed arrival"));
    }

    // Resolution has already rechecked the controlled Equipment target.
    // Effect attachment checks the untargeted recipient (including protection)
    // and returns false for an illegal, absent or already attached pair.
    attach_equipment(state, catalog, entry, equipment, subject, AttachmentPurpose::Effect)
}

/// Attach `entry.object.source` to the entering permanent from `entry.trigger_context`
/// (`TriggerContext::Entry` or `TriggerContext::SubscribedZone`).
///
/// Note: `attachments::prepare_equipment_attachment` returns `Ok(None)` for non-Equipment
/// (including Auras such as *Shielded by Faith*); `attachments.rs` currently provides only
/// entry-time Aura helpers (`prepare_aura_entry`, `resume_aura_entry`,
/// `validate_prepared_aura_attachment`), not a general Aura re-attach helper.
#[allow(dead_code)]
pub(super) fn attach_source_to_entry(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("attach_source_to_entry lost its source"))?;
    let entry_obj = match &entry.trigger_context {
        events::TriggerContext::Entry { permanent } => *permanent,
        events::TriggerContext::SubscribedZone { subject, .. } => *subject,
        _ => return Ok(false),
    };
    attach_equipment(state, catalog, entry, source, entry_obj, AttachmentPurpose::Effect)
}

/// Attach the entering permanent from `entry.trigger_context`
/// (`TriggerContext::Entry` or `TriggerContext::SubscribedZone`) to `target`.
#[allow(dead_code)]
pub(super) fn attach_entry_to_target(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
) -> Result<bool, Error> {
    let entry_obj = match &entry.trigger_context {
        events::TriggerContext::Entry { permanent } => *permanent,
        events::TriggerContext::SubscribedZone { subject, .. } => *subject,
        _ => return Ok(false),
    };
    attach_equipment(state, catalog, entry, entry_obj, target, AttachmentPurpose::Effect)
}

/// Resolve `Operation::UnattachSource` (CR 702.151b Reconfigure unattach).
///
/// Validates source presence, effective controller ownership, live battlefield
/// Equipment state, current reciprocal attachment link, and live Creature state
/// on the attached recipient before detaching and emitting `AttachmentChanged`.
///
/// Note on events: `EventKind::AttachmentChanged` currently requires a non-optional
/// `target: ObjectRef`; until `W13`/`W28` extends `EventKind` (e.g. `AttachmentDetached`
/// or `target: Option<ObjectRef>`), this emits `EventKind::AttachmentChanged` with
/// `target = link.recipient` and `previous = Some(link.recipient)`.
#[allow(dead_code)]
pub(super) fn unattach_source(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("reconfigure unattach lost its source"))?;
    if entry.object.kind == StackKind::ActivatedAbility && !entry.object.targets.is_empty() {
        return Err(invalid_state(
            "reconfigure unattach must not carry targets",
        ));
    }
    let Ok(card) = state.object(source) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
        return Ok(false);
    }
    let Some(link) = attachments::prepare_reconfigure_detach(state, source)? else {
        return Ok(false);
    };
    let legal = {
        let read = CharacteristicRead::new(state, catalog);
        let Some(source_facts) = read.current(source)? else {
            return Ok(false);
        };
        if source_facts.controller != entry.object.controller || !is_live_equipment(&source_facts) {
            return Ok(false);
        }
        let Some(recipient_facts) = read.current(link.recipient)? else {
            return Ok(false);
        };
        recipient_facts.has_type(CardType::Creature)
    };
    if !legal {
        return Ok(false);
    }
    commit_equipment_detach(state, catalog, entry, link)
}

fn commit_equipment_detach(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    link: attachments::AttachmentLink,
) -> Result<bool, Error> {
    let detached = state
        .detach(link.source)
        .map_err(|error| effect_error(entry, error))?;
    if detached != Some(AttachmentTarget::Object(link.recipient)) {
        return Err(invalid_state(
            "equipment unattach endpoint changed before commit",
        ));
    }
    emit_attachment_event(
        state,
        catalog,
        entry,
        EventKind::AttachmentChanged {
            source: link.source,
            target: link.recipient,
            previous: Some(link.recipient),
        },
        link.source,
        false,
    )?;
    Ok(true)
}

/// CR 701.66a: Check whether `target` is currently a live, face-up, phased-in
/// battlefield land using current layered characteristics (never cached across
/// source departure or type-changing effects).
#[allow(dead_code)]
pub(super) fn earthbend_target_is_live_land(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<bool, Error> {
    let Ok(card) = state.object(target) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
        return Ok(false);
    }
    let Some(facts) = layers::current_characteristics(state, catalog, target)? else {
        return Ok(false);
    };
    Ok(facts.has_type(CardType::Land))
}

/// CR 701.66a: Resolve the `+1/+1` counter count for an earthbend effect.
#[allow(dead_code)]
pub(super) fn resolve_earthbend_counter_amount(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
) -> Result<u32, Error> {
    let magnitude = amounts::magnitude(state, catalog, entry, amount)?;
    u32::try_from(magnitude).map_err(|_| invalid_state("earthbend counter amount exceeds u32 range"))
}

/// CR 701.66a: Place `count` `+1/+1` counters on an earthbent land atomically
/// through the canonical counter prepare/commit path. Returns `Ok(false)` when
/// `count == 0` (CR 614.6 / CR 122.6).
#[allow(dead_code)]
pub(super) fn place_earthbend_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    count: u32,
) -> Result<bool, Error> {
    if count == 0 {
        return Ok(false);
    }
    let legs = vec![ResolvedCounterLeg {
        object: target,
        counter: CounterKind::PlusOnePlusOne,
        direction: CounterDirection::Place,
        amount: count,
        cause: cause(entry),
    }];
    let prepared = events::prepare_resolved_counters_with_actor(
        state,
        legs,
        Some(entry.object.controller),
    )
        .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(!receipts.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId, Zone,
    };

    const CREATURE_ID: &str = "40000000-0000-0000-0000-000000000001";

    fn creature_def() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: CREATURE_ID.into(),
            name: "Dynamic Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{CREATURE_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn test_entry(controller: SeatId, source: Option<ObjectRef>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller,
                kind: StackKind::TriggeredAbility,
                source,
                program: ProgramRef {
                    card: CREATURE_ID.into(),
                    ability: Some(format!("{CREATURE_ID}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn keywords_unique_rejects_duplicates() {
        assert!(keywords_unique(&[]));
        assert!(keywords_unique(&[Keyword::Flying, Keyword::Trample]));
        assert!(!keywords_unique(&[Keyword::Trample, Keyword::Trample]));
    }

    #[test]
    fn conditional_target_modifier_reads_live_counters_and_enchantment_type() {
        use crate::game::artifacts::object_predicate::ObjectStatePredicate;
        let mut enchantment = creature_def();
        enchantment.id = "40000000-0000-0000-0000-000000000093".into();
        enchantment.abilities[0].id = format!("{}:spell",enchantment.id);
        enchantment.card_types.push(CardType::Enchantment);
        let enchantment_id=enchantment.id.clone();
        let catalog=fixture_catalog_v6(vec![creature_def(),enchantment]).unwrap();
        let owner=SeatId(0);
        let mut state=State::from_fixture(&catalog,Fixture {
            game_id:"conditional-target".into(),seed:1,first_player:owner,config:GameConfig::default(),
            players:["A","B"].into_iter().map(|label|FixturePlayer{label:label.into(),life:40}).collect(),
            cards:[CREATURE_ID,enchantment_id.as_str()].into_iter().map(|definition|FixtureCard{
                definition:definition.into(),owner,controller:owner,zone:Zone::Battlefield,tapped:false,commander:false,
            }).collect(),
        }).unwrap();
        let ordinary=state.battlefield().find(|card|card.definition==CREATURE_ID).unwrap().reference();
        let enchanted_type=state.battlefield().find(|card|card.definition==enchantment_id).unwrap().reference();
        let entry=test_entry(owner,None);
        let battlefield=ObjectPredicate { zones:vec![Zone::Battlefield],..Default::default() };
        let counters=ObjectPredicate { state_predicate:Some(ObjectStatePredicate {
            has_any_counter:Some(true),..Default::default() }),..battlefield.clone() };
        let grants=Modifier { keywords:vec![Keyword::Flying],..Default::default() };
        assert!(!modify_target(&mut state,&catalog,&entry,ordinary,&grants,Some(&counters)).unwrap());
        state.add_counters(ordinary,"+1/+1",1).unwrap();
        assert!(modify_target(&mut state,&catalog,&entry,ordinary,&grants,Some(&counters)).unwrap());
        let alternatives=ObjectPredicate { any_of:vec![
            ObjectPredicate { state_predicate:Some(ObjectStatePredicate { enchanted:Some(true),..Default::default() }),
                ..battlefield.clone() },
            ObjectPredicate { types_all:vec![CardType::Creature,CardType::Enchantment],..battlefield.clone() },
        ],..battlefield };
        assert!(!target_matches_condition(&state,&catalog,&entry,ordinary,Some(&alternatives)).unwrap());
        assert!(target_matches_condition(&state,&catalog,&entry,enchanted_type,Some(&alternatives)).unwrap());
    }

    #[test]
    fn modify_source_applies_live_and_skips_departed_source() {
        let catalog = fixture_catalog_v6(vec![creature_def()]).unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "modifier-source-test".into(),
                seed: 3,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let bear = state
            .card(state.objects_in(owner, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let entry = test_entry(owner, Some(bear));
        let boost = Modifier {
            granted_abilities: Vec::new(),
            power: 3,
            toughness: 3,
            keywords: vec![Keyword::Trample],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        assert!(modify_source(&mut state, &catalog, &entry, &boost).unwrap());
        let facts = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(5), Some(5)));
        assert!(facts.has_keyword(Keyword::Trample));

        state.move_object(bear, Zone::Graveyard, None).unwrap();
        assert!(!modify_source(&mut state, &catalog, &entry, &boost).unwrap());
    }

    const EQUIPMENT_ID: &str = "40000000-0000-0000-0000-000000000002";

    fn equipment_def() -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: EQUIPMENT_ID.into(),
            name: "Reconfigure Blade".into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["equipment".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{EQUIPMENT_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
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
    fn source_and_selection_eot_batches_record_exact_timestamps_and_layers() {
        let catalog = fixture_catalog_v6(vec![creature_def()]).unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "modifier-batch-test".into(),
                seed: 5,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let bears: Vec<ObjectRef> = state
            .objects_in(owner, Zone::Battlefield)
            .iter()
            .copied()
            .map(|id| state.card(id).unwrap().reference())
            .collect();
        let entry = test_entry(owner, Some(bears[0]));

        let stats_only = Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 2,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        let source_batch =
            apply_source_characteristics_until_end_of_turn(&mut state, &catalog, &entry, &stats_only)
                .unwrap()
                .unwrap();
        assert_eq!(source_batch.recipients, vec![bears[0]]);
        assert_eq!(source_batch.applied_turn, state.turn_sequence());
        assert_eq!(source_batch.timestamp, None);
        assert_eq!(source_batch.layers, vec![LayerStep::PowerToughnessModify]);

        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let with_kw = Modifier {
            granted_abilities: Vec::new(),
            power: 2,
            toughness: 2,
            keywords: vec![Keyword::Trample],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        let stamp_before = state.timestamp();
        let selection_batch = modify_all_matching_permanents_until_end_of_turn(
            &mut state,
            &catalog,
            &entry,
            &predicate,
            &with_kw,
        )
        .unwrap()
        .unwrap();
        assert_eq!(selection_batch.recipients, bears);
        assert_eq!(selection_batch.timestamp, Some(stamp_before + 1));
        assert_eq!(
            selection_batch.layers,
            vec![LayerStep::Ability, LayerStep::PowerToughnessModify]
        );
        layers::validate_journal(&state, &catalog).unwrap();
    }

    #[test]
    fn omitted_equipment_group_never_shifts_the_recipient_into_slot_zero() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
        use crate::game::state::ObjectKind;
        use crate::game::wire::Target;
        let catalog = fixture_catalog_v6(vec![creature_def(), equipment_def()]).unwrap();
        let owner = SeatId(0);
        let mut state = State::empty("optional-attachment".into(),7,owner,GameConfig::default(),
            [("A".into(),40),("B".into(),40)]).unwrap();
        let mut insert = |id: &str| state.insert_card(FixtureCard {
            definition:id.into(), owner, controller:owner, zone:Zone::Battlefield, tapped:false, commander:false,
        }, ObjectKind::Card).unwrap();
        let source = insert(CREATURE_ID);
        let equipment = insert(EQUIPMENT_ID);
        let group = |id, count| DeclaredTargetGroup {
            group:TargetGroupId(id),count,controllers:vec![],
        };
        let mut entry = test_entry(owner, Some(source));
        for (first,second,object) in [(0,1,source),(1,0,equipment)] {
            entry.triggered_target_groups = vec![group(0,first),group(1,second)];
            entry.object.targets = vec![Target::Object { object }];
            assert!(!attach_target_equipment(&mut state,&catalog,&entry,false).unwrap());
            assert!(attachments::current_object_attachment(&state,equipment).unwrap().is_none());
        }
        entry.object.targets.clear();
        entry.triggered_target_groups = vec![group(0,0)];
        assert!(!attach_target_equipment(&mut state,&catalog,&entry,true).unwrap());
        assert!(attach_target_equipment(&mut state,&catalog,&entry,false).is_err());
    }

    #[test]
    fn unattach_source_validates_ownership_and_emits_attachment_changed() {
        let catalog = fixture_catalog_v6(vec![creature_def(), equipment_def()]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "unattach-source-test".into(),
                seed: 7,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: EQUIPMENT_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let ids = state.objects_in(owner, Zone::Battlefield);
        let bear = state.card(ids[0]).unwrap().reference();
        let equipment = state.card(ids[1]).unwrap().reference();
        state.attach_to_object(equipment, bear).unwrap();

        let wrong_controller = test_entry(opponent, Some(equipment));
        assert!(!unattach_source(&mut state, &catalog, &wrong_controller).unwrap());
        assert!(attachments::current_object_attachment(&state, equipment).unwrap().is_some());

        let valid = test_entry(owner, Some(equipment));
        assert!(unattach_source(&mut state, &catalog, &valid).unwrap());
        assert!(attachments::current_object_attachment(&state, equipment).unwrap().is_none());
        assert!(events::journal(&state).iter().any(|event| matches!(
            event.kind,
            EventKind::AttachmentChanged {
                source,
                target,
                previous: Some(prev),
            } if source == equipment && target == bear && prev == bear
        )));
        assert!(!unattach_source(&mut state, &catalog, &valid).unwrap());

        // An effect may detach another player's already tapped Equipment.
        state.attach_to_object(equipment, bear).unwrap();
        state.set_tapped(equipment, true).unwrap();
        let link = attachments::current_object_attachment(&state, equipment).unwrap().unwrap();
        assert!(commit_equipment_detach(&mut state, &catalog, &wrong_controller, link).unwrap());
        assert!(state.object(equipment).unwrap().attached_to.is_none());
        assert!(state.object(equipment).unwrap().tapped);
    }

    #[test]
    fn modifier_layer_steps_and_eot_expiry_track_distinct_subject_and_removals() {
        let remove_only = Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: vec![Keyword::Flying],
            protection: Vec::new(),
        };
        assert_eq!(modifier_layer_steps(&remove_only), vec![LayerStep::Ability]);

        let catalog = fixture_catalog_v6(vec![creature_def()]).unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "target-modifier-subject-expiry".into(),
                seed: 13,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let ids = state.objects_in(owner, Zone::Battlefield);
        let source = state.card(ids[0]).unwrap().reference();
        let target = state.card(ids[1]).unwrap().reference();
        let entry = test_entry(owner, Some(source));

        let pump = Modifier {
            granted_abilities: Vec::new(),
            power: 4,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        assert!(modify_target(&mut state, &catalog, &entry, target, &pump, None).unwrap());
        let src_facts = layers::current_characteristics(&state, &catalog, source)
            .unwrap()
            .unwrap();
        let tgt_facts = layers::current_characteristics(&state, &catalog, target)
            .unwrap()
            .unwrap();
        assert_eq!((src_facts.power, src_facts.toughness), (Some(2), Some(2)));
        assert_eq!((tgt_facts.power, tgt_facts.toughness), (Some(6), Some(2)));

        layers::expire_end_of_turn(&mut state);
        let tgt_after = layers::current_characteristics(&state, &catalog, target)
            .unwrap()
            .unwrap();
        assert_eq!((tgt_after.power, tgt_after.toughness), (Some(2), Some(2)));

        let invalid_empty = Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        let off_board_entry = test_entry(owner, None);
        assert!(
            apply_source_characteristics_until_end_of_turn(
                &mut state,
                &catalog,
                &off_board_entry,
                &invalid_empty,
            )
            .is_err()
        );
    }

    #[test]
    fn modify_bound_entry_object_targets_distinct_incarnation_and_expires() {
        let catalog = fixture_catalog_v6(vec![creature_def()]).unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "bound-entry-modifier-test".into(),
                seed: 19,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let ids = state.objects_in(owner, Zone::Battlefield);
        let source = state.card(ids[0]).unwrap().reference();
        let entrant = state.card(ids[1]).unwrap().reference();
        let boost = Modifier {
            granted_abilities: Vec::new(),
            power: 2,
            toughness: 0,
            keywords: vec![Keyword::Haste],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };

        // Wrong trigger context fails closed.
        let wrong_ctx = test_entry(owner, Some(source));
        assert!(modify_bound_entry_object(&mut state, &catalog, &wrong_ctx, &boost).is_err());

        // Distinct source vs entrant; removing source before resolution still buffs entrant.
        let mut entry = test_entry(owner, Some(source));
        entry.trigger_context = events::TriggerContext::Entry { permanent: entrant };
        state.move_object(source, Zone::Graveyard, None).unwrap();
        assert!(modify_bound_entry_object(&mut state, &catalog, &entry, &boost).unwrap());
        let facts = layers::current_characteristics(&state, &catalog, entrant)
            .unwrap()
            .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(4), Some(2)));
        assert!(facts.has_keyword(Keyword::Haste));

        // End of turn expires the modifier cleanly.
        layers::expire_end_of_turn(&mut state);
        let expired = layers::current_characteristics(&state, &catalog, entrant)
            .unwrap()
            .unwrap();
        assert_eq!((expired.power, expired.toughness), (Some(2), Some(2)));
        assert!(!expired.has_keyword(Keyword::Haste));

        // Leaving and re-entering creates a distinct incarnation (CR 400.7).
        let gy = state.move_object(entrant, Zone::Graveyard, None).unwrap();
        let reentered = state
            .move_object(gy, Zone::Battlefield, Some(owner))
            .unwrap();
        assert_ne!(reentered.incarnation, entrant.incarnation);
        assert!(!modify_bound_entry_object(&mut state, &catalog, &entry, &boost).unwrap());
        let reentered_facts = layers::current_characteristics(&state, &catalog, reentered)
            .unwrap()
            .unwrap();
        assert_eq!(
            (reentered_facts.power, reentered_facts.toughness),
            (Some(2), Some(2))
        );
    }

    #[test]
    fn modify_bound_attacker_dynamic_evaluates_query_and_skips_departed() {
        use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity};
        use crate::game::artifacts::ControllerRelation;
        use crate::game::combat::AttackRecipient;

        let catalog = fixture_catalog_v6(vec![creature_def()]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "bound-attacker-dynamic-test".into(),
                seed: 23,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let ids = state.objects_in(owner, Zone::Battlefield);
        let source = state.card(ids[0]).unwrap().reference();
        let attacker = state.card(ids[1]).unwrap().reference();
        let creature_count = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };

        // Non-attack trigger context fails closed.
        let wrong_ctx = test_entry(owner, Some(source));
        assert!(
            modify_bound_attacker_dynamic(
                &mut state,
                &catalog,
                &wrong_ctx,
                &creature_count,
                &creature_count,
                &[],
            )
            .is_err()
        );

        let mut entry = test_entry(owner, Some(source));
        entry.trigger_context = events::TriggerContext::Attack {
            declaration: EventId(1),
            member: 0,
            attacker,
            recipient: AttackRecipient::Player(opponent),
        };
        assert!(
            modify_bound_attacker_dynamic(
                &mut state,
                &catalog,
                &entry,
                &creature_count,
                &creature_count,
                &[],
            )
            .unwrap()
        );
        let src_facts = layers::current_characteristics(&state, &catalog, source)
            .unwrap()
            .unwrap();
        let atk_facts = layers::current_characteristics(&state, &catalog, attacker)
            .unwrap()
            .unwrap();
        assert_eq!((src_facts.power, src_facts.toughness), (Some(2), Some(2)));
        assert_eq!((atk_facts.power, atk_facts.toughness), (Some(4), Some(4)));

        use crate::game::artifacts::instruction::AttackerCount;
        // Both permanents are creatures. The source counts, the attacker does not.
        assert!(modify_counted_attacker(&mut state, &catalog, &entry,
            AttackerCount::OtherControlledCreatures).unwrap());
        let changed = layers::current_characteristics(&state, &catalog, attacker).unwrap().unwrap();
        assert_eq!((changed.power, changed.toughness), (Some(5), Some(5)));
        assert!(!modify_counted_attacker(&mut state, &catalog, &entry,
            AttackerCount::OtherAttackersSharingCreatureType).unwrap());
        assert!(modify_counted_attacker(&mut state, &catalog, &wrong_ctx,
            AttackerCount::OtherControlledCreatures).is_err());

        // Duplicate keyword fails closed.
        assert!(
            modify_bound_attacker_dynamic(
                &mut state,
                &catalog,
                &entry,
                &AmountExpr::Fixed(0),
                &AmountExpr::Fixed(0),
                &[Keyword::Haste, Keyword::Haste],
            )
            .is_err()
        );

        // Departed attacker skips cleanly.
        state.move_object(attacker, Zone::Graveyard, None).unwrap();
        assert!(
            !modify_bound_attacker_dynamic(
                &mut state,
                &catalog,
                &entry,
                &creature_count,
                &creature_count,
                &[],
            )
            .unwrap()
        );
    }

    #[test]
    fn multiply_stat_delta_handles_positive_zero_negative_and_overflow() {
        assert_eq!(multiply_stat_delta(Some(2), 2).unwrap(), 2);
        assert_eq!(multiply_stat_delta(Some(3), 3).unwrap(), 6);
        assert_eq!(multiply_stat_delta(Some(0), 2).unwrap(), 0);
        assert_eq!(multiply_stat_delta(None, 2).unwrap(), 0);
        // CR 107.1b: no floor on negative doubled power/toughness.
        assert_eq!(multiply_stat_delta(Some(-2), 2).unwrap(), -2);
        assert_eq!(multiply_stat_delta(Some(-2), 3).unwrap(), -4);
        assert!(multiply_stat_delta(Some(i32::MAX), 2).is_err());
        assert!(multiply_stat_delta(Some(i32::MIN), 2).is_err());
    }

    #[test]
    fn multiply_stats_applies_independent_layer7c_deltas_and_keywords() {
        use crate::game::artifacts::instruction::{
            MultipliedStat, MultiplyStatsTarget, SourceAttachmentRelation,
        };
        use crate::game::artifacts::ControllerRelation;
        use crate::game::combat::AttackRecipient;

        let mut zero_pow_def = creature_def();
        zero_pow_def.id = "40000000-0000-0000-0000-000000000002".into();
        zero_pow_def.name = "Zero Wall".into();
        zero_pow_def.power = Some(0);
        zero_pow_def.toughness = Some(4);
        zero_pow_def.abilities[0].id = format!("{}:spell", zero_pow_def.id);

        let mut equip_def = creature_def();
        equip_def.id = "40000000-0000-0000-0000-000000000003".into();
        equip_def.name = "Test Jet".into();
        equip_def.card_types = vec![CardType::Artifact];
        equip_def.subtypes = vec!["equipment".into()];
        equip_def.power = None;
        equip_def.toughness = None;
        equip_def.abilities[0].id = format!("{}:spell", equip_def.id);

        let catalog = fixture_catalog_v6(vec![creature_def(), zero_pow_def, equip_def]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "multiply-stats-test".into(),
                seed: 29,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: "40000000-0000-0000-0000-000000000002".into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: "40000000-0000-0000-0000-000000000003".into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let ids = state.objects_in(owner, Zone::Battlefield);
        let bear = state.card(ids[0]).unwrap().reference();
        let wall = state.card(ids[1]).unwrap().reference();
        let equip = state.card(ids[2]).unwrap().reference();

        // Double bear's power twice independently: 2/2 -> 4/2 -> 8/2.
        let bear_entry = test_entry(owner, Some(bear));
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &bear_entry,
                &MultiplyStatsTarget::Source,
                MultipliedStat::Power,
                2,
                &[],
                None,
            )
            .unwrap()
        );
        let f1 = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert_eq!((f1.power, f1.toughness), (Some(4), Some(2)));
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &bear_entry,
                &MultiplyStatsTarget::Source,
                MultipliedStat::Power,
                2,
                &[],
                None,
            )
            .unwrap()
        );
        let f2 = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert_eq!((f2.power, f2.toughness), (Some(8), Some(2)));

        // Zero-power creature with no keywords installs no empty modifier.
        let wall_entry = test_entry(owner, Some(wall));
        assert!(
            !multiply_stats(
                &mut state,
                &catalog,
                &wall_entry,
                &MultiplyStatsTarget::Target { slot: 0 },
                MultipliedStat::Power,
                2,
                &[],
                Some(wall),
            )
            .unwrap()
        );
        // Zero-power creature with granted keyword still grants FirstStrike (Legion Leadership).
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &wall_entry,
                &MultiplyStatsTarget::Target { slot: 0 },
                MultipliedStat::Power,
                2,
                &[Keyword::FirstStrike],
                Some(wall),
            )
            .unwrap()
        );
        let wf = layers::current_characteristics(&state, &catalog, wall)
            .unwrap()
            .unwrap();
        assert_eq!((wf.power, wf.toughness), (Some(0), Some(4)));
        assert!(wf.has_keyword(Keyword::FirstStrike));

        // Negative effective power doubles without flooring: 0 - 3 = -3 -> -6 (delta -3).
        layers::add_until_end_of_turn_set(
            &mut state,
            &catalog,
            &[wall],
            Modifier {
                power: -3,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        )
        .unwrap();
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &wall_entry,
                &MultiplyStatsTarget::Target { slot: 0 },
                MultipliedStat::Power,
                2,
                &[],
                Some(wall),
            )
            .unwrap()
        );
        let wf_neg = layers::current_characteristics(&state, &catalog, wall)
            .unwrap()
            .unwrap();
        assert_eq!((wf_neg.power, wf_neg.toughness), (Some(-6), Some(4)));

        // SourceAttachment (Junk Jet): unattached fizzles; attached to bear doubles bear's power.
        let equip_entry = test_entry(owner, Some(equip));
        let equipped_target = MultiplyStatsTarget::SourceAttachment {
            relation: SourceAttachmentRelation::EquippedObject,
            required_types: vec![CardType::Creature],
            required_color: None,
        };
        assert!(
            !multiply_stats(
                &mut state,
                &catalog,
                &equip_entry,
                &equipped_target,
                MultipliedStat::Power,
                2,
                &[],
                None,
            )
            .unwrap()
        );
        state.attach_to_object_with_effect(equip, bear, None).unwrap();
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &equip_entry,
                &equipped_target,
                MultipliedStat::Power,
                2,
                &[],
                None,
            )
            .unwrap()
        );
        let bf_eq = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert_eq!((bf_eq.power, bf_eq.toughness), (Some(16), Some(2)));

        // Predicate with exclude_source + Vigilance (God-Eternal Rhonas): excludes bear,
        // doubles wall's toughness (4 -> 8) and grants Vigilance to wall only.
        let pred_target = MultiplyStatsTarget::Predicate {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            exclude_source: true,
        };
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &bear_entry,
                &pred_target,
                MultipliedStat::PowerAndToughness,
                2,
                &[Keyword::Vigilance],
                None,
            )
            .unwrap()
        );
        let bf_after_pred = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert_eq!((bf_after_pred.power, bf_after_pred.toughness), (Some(16), Some(2)));
        assert!(!bf_after_pred.has_keyword(Keyword::Vigilance));
        let wf_after_pred = layers::current_characteristics(&state, &catalog, wall)
            .unwrap()
            .unwrap();
        assert_eq!((wf_after_pred.power, wf_after_pred.toughness), (Some(-12), Some(8)));
        assert!(wf_after_pred.has_keyword(Keyword::Vigilance));

        // EventPermanent requires an attack or entry trigger context.
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &bear_entry,
                &MultiplyStatsTarget::EventPermanent,
                MultipliedStat::Power,
                2,
                &[],
                None,
            )
            .is_err()
        );
        let mut atk_entry = test_entry(owner, Some(equip));
        atk_entry.trigger_context = events::TriggerContext::Attack {
            declaration: EventId(1),
            member: 0,
            attacker: bear,
            recipient: AttackRecipient::Player(opponent),
        };
        assert!(
            multiply_stats(
                &mut state,
                &catalog,
                &atk_entry,
                &MultiplyStatsTarget::EventPermanent,
                MultipliedStat::Power,
                3,
                &[],
                None,
            )
            .unwrap()
        );
        let bf_tripled = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert_eq!((bf_tripled.power, bf_tripled.toughness), (Some(48), Some(2)));
    }
}
