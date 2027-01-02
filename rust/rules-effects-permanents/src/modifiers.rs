//! Exact recipient sets and single-target resolution modifiers.

#[allow(unused_imports)] use crate::ext_prelude::*;
use super::{cause, completed, effect_error, invalid_artifact, invalid_state};
use crate::artifacts::continuous::{GrantedAbility, TemporaryLandMana};
use crate::artifacts::instruction::{AttackerCount, MultipliedStat, MultiplyStatsTarget};
use crate::artifacts::quantity::{AmountExpr, ObjectRead, QuantityModifier, QueryReduction};
use crate::artifacts::{CardType, Catalog, ControllerRelation, ControllerSeatBinding, CounterKind, Keyword, ObjectPredicate};
use crate::compat::CharacteristicFactsAccessExt as _;
use crate::events::{CommittedTapCause, EventId, EventKind, TriggerContext};
use crate::host::{AttachmentLink, AttachmentPurpose, CounterDirection, EffectsPermanentsHost, LayerStep, MatchContext, Modifier, ResolvedCounterLeg};
use crate::layers::CharacteristicFacts;
use crate::scheduler::{StackEntry, StackKind};
use crate::state::{AttachmentTarget, ObjectRef, State, Zone};
use crate::wire::{Error, Target};
use std::collections::BTreeMap;

pub use np_card_program::vocabulary::keywords::keywords_unique;

pub fn growth_of_turned_face_up_creature(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32) -> Result<bool, Error> {
    let TriggerContext::TurnedFaceUp { event, permanent } = entry.trigger_context else { return Err(invalid_state("growth requires the committed face-up occurrence")); };
    if !matches!(host.event_at(state, event).map(|r| &r.kind), Some(EventKind::TurnedFaceUp { permanent: s, controller, facts, .. }) if *s == permanent && *controller == entry.object.controller && facts.has_type(CardType::Creature))
    { return Err(invalid_state("growth has a mismatched face-up receipt")); }
    if !state.object(permanent).is_ok_and(|o| o.zone == Zone::Battlefield && !o.phased_out) || !host.current_characteristics(state, catalog, permanent)?.is_some_and(|f| f.has_type(CardType::Creature)) { return Ok(false); }
    host.add_until_end_of_turn(state, catalog, permanent, Modifier { power, toughness, ..Default::default() })?;
    Ok(true)
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[allow(dead_code)]
pub struct RegisteredModifierBatch { pub(crate) recipients: Vec<ObjectRef>, pub(crate) applied_turn: u64, pub(crate) timestamp: Option<u64>, pub(crate) layers: Vec<LayerStep> }

fn modifier_layer_steps(modifier: &Modifier) -> Vec<LayerStep> {
    let mut steps = Vec::new();
    if !modifier.keywords.is_empty() || !modifier.remove_keywords.is_empty() || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty() { steps.push(LayerStep::Ability); }
    if modifier.power != 0 || modifier.toughness != 0 { steps.push(LayerStep::PowerToughnessModify); }
    steps
}

fn resolve_amount_delta(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr) -> Result<i32, Error> {
    let magnitude = match amount {
        AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } if matches!(quantity.reduction, QueryReduction::Maximum(_)) => host.snapshot_maximum_stat(state, catalog, entry, quantity)?,
        _ => host.magnitude_amount(state, catalog, entry, amount)?,
    };
    i32::try_from(magnitude).map_err(|_| invalid_state("dynamic modifier amount exceeds i32 range"))
}

enum EotPayload<'a> { Fixed(&'a Modifier), Quantity { quantity: &'a QuantityModifier, keywords: &'a [Keyword] } }

fn context(entry: &StackEntry) -> MatchContext { MatchContext { controller: entry.object.controller, source: entry.object.source } }

fn target_matches_condition(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, condition: Option<&ObjectPredicate>) -> Result<bool, Error> {
    let Some(predicate) = condition else { return Ok(true); };
    let Ok(card) = state.object(target) else { return Ok(false); };
    let Some(facts) = host.current_characteristics(state, catalog, target)? else { return Ok(false); };
    Ok(host.matches_with_state(state, catalog, card, &facts, predicate, context(entry)))
}

fn register_eot_modifiers(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, recipients: &[ObjectRef], payload: EotPayload<'_>) -> Result<Option<RegisteredModifierBatch>, Error> {
    if recipients.is_empty() { return Ok(None); }
    let modifier = match payload {
        EotPayload::Fixed(m) => m.clone(),
        EotPayload::Quantity { quantity, keywords } => {
            if !keywords_unique(keywords) { return Err(invalid_artifact("duplicate keywords in temporary modifier")); }
            let Some((power, toughness)) = host.quantity_stat_deltas(state, catalog, quantity, context(entry))? else { return Ok(None); };
            let m = Modifier { power, toughness, keywords: keywords.to_vec(), ..Default::default() };
            if m.is_empty() { return Ok(None); }
            m
        }
    };
    let (before_ts, applied_turn) = (state.timestamp, state.turn_sequence());
    host.add_until_end_of_turn_set(state, catalog, recipients, modifier.clone())?;
    Ok(Some(RegisteredModifierBatch { recipients: recipients.to_vec(), applied_turn, timestamp: (state.timestamp != before_ts).then_some(state.timestamp), layers: modifier_layer_steps(&modifier) }))
}

fn apply_eot_modifiers(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, recipients: &[ObjectRef], payload: EotPayload<'_>) -> Result<bool, Error> {
    Ok(register_eot_modifiers(host, state, catalog, entry, recipients, payload)?.is_some())
}

pub fn double_target_power_by_announced_x(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let Some(target) = host.legal_target_object(state, catalog, entry, 0)? else { return Ok(false); };
    let mut changed = false;
    for _ in 0..host.paid_announced_x(state, catalog, entry)? {
        let power = host.current_characteristics(state, catalog, target)?.and_then(|f| f.power).ok_or_else(|| invalid_state("doubling target creature lacks current power"))?;
        if power == 0 { break; }
        changed |= modify_target(host, state, catalog, entry, target, &Modifier { power, ..Default::default() }, None)?;
    }
    Ok(changed)
}

pub fn modify_target(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, modifier: &Modifier, condition: Option<&ObjectPredicate>) -> Result<bool, Error> {
    if !target_matches_condition(host, state, catalog, entry, target, condition)? { return Ok(false); }
    apply_eot_modifiers(host, state, catalog, entry, &[target], EotPayload::Fixed(modifier))
}

pub fn modify_target_quantity(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, quantity: &QuantityModifier, keywords: &[Keyword], condition: Option<&ObjectPredicate>) -> Result<bool, Error> {
    if !target_matches_condition(host, state, catalog, entry, target, condition)? { return Ok(false); }
    apply_eot_modifiers(host, state, catalog, entry, &[target], EotPayload::Quantity { quantity, keywords })
}

pub fn modify_source(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier) -> Result<bool, Error> {
    let Some(source) = host.live_battlefield_source(state, entry) else { return Ok(false); };
    apply_eot_modifiers(host, state, catalog, entry, &[source], EotPayload::Fixed(modifier))
}

fn multiply_stat_delta(stat: Option<i32>, factor: u32) -> Result<i32, Error> {
    let base = stat.unwrap_or(0);
    let factor = i32::try_from(factor).map_err(|_| invalid_state("stat multiplier factor exceeds i32 range"))?;
    base.checked_mul(factor).ok_or_else(|| invalid_state("stat multiplier result overflows i32"))?.checked_sub(base).ok_or_else(|| invalid_state("stat multiplier delta overflows i32"))
}

fn resolve_event_permanent_object(entry: &StackEntry) -> Result<ObjectRef, Error> {
    match &entry.trigger_context {
        TriggerContext::Attack { attacker, .. } => Ok(*attacker),
        TriggerContext::Entry { permanent } => Ok(*permanent),
        TriggerContext::SubscribedZone { subject, .. } => Ok(*subject),
        _ => Err(invalid_state("stat multiplier event_permanent target requires an attack or entry trigger context")),
    }
}

#[allow(clippy::too_many_arguments)]
pub fn multiply_stats(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: &MultiplyStatsTarget, stat: MultipliedStat, factor: u32, keywords: &[Keyword], bound_target: Option<ObjectRef>) -> Result<bool, Error> {
    if factor < 2 { return Err(invalid_artifact("multiply_stats requires factor >= 2")); }
    if !keywords_unique(keywords) { return Err(invalid_artifact("duplicate keyword in multiply_stats")); }
    let candidates: Vec<ObjectRef> = match target {
        MultiplyStatsTarget::Source => host.live_battlefield_source(state, entry).into_iter().collect(),
        MultiplyStatsTarget::Target { .. } => bound_target.into_iter().collect(),
        MultiplyStatsTarget::EventPermanent => vec![resolve_event_permanent_object(entry)?],
        MultiplyStatsTarget::SourceAttachment { required_types, required_color, .. } => {
            let Some(source) = host.live_battlefield_source(state, entry) else { return Ok(false); };
            super::attached_permanent::resolve_attached_permanent(host, state, catalog, source, required_types, *required_color)?.into_iter().collect()
        }
        MultiplyStatsTarget::Predicate { predicate, exclude_source } => {
            let matched = host.select_battlefield(state, catalog, predicate, context(entry))?;
            if *exclude_source { matched.into_iter().filter(|o| entry.object.source.is_none_or(|s| s.id != o.id)).collect() } else { matched }
        }
    };
    if candidates.is_empty() { return Ok(false); }
    let mut groups: BTreeMap<(i32, i32), Vec<ObjectRef>> = BTreeMap::new();
    for obj in candidates {
        if !state.object(obj).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { continue; }
        let Some(facts) = host.current_characteristics(state, catalog, obj)? else { continue; };
        if !facts.has_type(CardType::Creature) { continue; }
        let pd = match stat { MultipliedStat::Power | MultipliedStat::PowerAndToughness => multiply_stat_delta(facts.power, factor)?, MultipliedStat::Toughness => 0 };
        let td = match stat { MultipliedStat::Toughness | MultipliedStat::PowerAndToughness => multiply_stat_delta(facts.toughness, factor)?, MultipliedStat::Power => 0 };
        groups.entry((pd, td)).or_default().push(obj);
    }
    let mut changed = false;
    for ((power, toughness), recipients) in groups {
        let m = Modifier { power, toughness, keywords: keywords.to_vec(), ..Default::default() };
        if m.is_empty() { continue; }
        host.add_until_end_of_turn_set(state, catalog, &recipients, m)?;
        changed = true;
    }
    Ok(changed)
}

pub fn modify_power_cost_permanent(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier) -> Result<bool, Error> {
    let TriggerContext::Tap { event } = entry.trigger_context else { return Err(invalid_state("power cost modifier requires its actual contributor tap")); };
    let receipt = host.event_at(state, event).ok_or_else(|| invalid_state("power cost contributor receipt is absent"))?;
    let EventKind::TapChanged { before, cause: CommittedTapCause::PowerCost { permanent, .. }, tapped: true, payment: Some(payment) } = &receipt.kind
    else { return Err(invalid_state("power cost modifier requires a committed selected tap")); };
    if entry.object.source != Some(before.reference) || payment.payer != before.controller || payment.slot != crate::artifacts::cost::CostSlotId::SOURCE {
        return Err(invalid_state("power cost modifier changed its paid source"));
    }
    if !state.object(*permanent).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(false); }
    apply_eot_modifiers(host, state, catalog, entry, &[*permanent], EotPayload::Fixed(modifier))
}

pub fn modify_bound_entry_object(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier) -> Result<bool, Error> {
    if !modifier.is_valid() { return Err(invalid_artifact("invalid bound entry object modifier")); }
    let entrant = match &entry.trigger_context {
        TriggerContext::Entry { permanent } => *permanent,
        TriggerContext::SubscribedZone { subject, event } => match host.event_at(state, *event).map(|r| &r.kind) {
            Some(EventKind::ZoneChanged { destination: Zone::Battlefield, to: Some(a), .. }) if *a == *subject => *subject,
            _ => return Err(invalid_state("bound entry object modifier requires a battlefield entry event")),
        },
        _ => return Err(invalid_state("bound entry object modifier requires an entry trigger context")),
    };
    if modifier.is_empty() || !state.object(entrant).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(false); }
    apply_eot_modifiers(host, state, catalog, entry, &[entrant], EotPayload::Fixed(modifier))
}

pub fn modify_counted_attacker(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, count: AttackerCount) -> Result<bool, Error> {
    let TriggerContext::Attack { attacker, .. } = entry.trigger_context else { return Err(invalid_state("creature count requires the declared attacker")); };
    let Some(subject) = host.current_characteristics(state, catalog, attacker)?.filter(|f| f.zone == Zone::Battlefield) else { return Ok(false); };
    let mut other = 0i32;
    for card in state.battlefield().filter(|c| !c.phased_out && c.reference() != attacker) {
        let candidate = card.reference();
        let Some(facts) = host.current_characteristics(state, catalog, candidate)? else { continue; };
        if !facts.has_type(CardType::Creature) { continue; }
        let matched = match count {
            AttackerCount::OtherControlledCreatures => facts.controller == entry.object.controller,
            AttackerCount::OtherAttackersSharingCreatureType => host.is_attacking(state, candidate)
                && (subject.all_creature_types || facts.all_creature_types || subject.subtypes.iter().any(|s| facts.subtypes.iter().any(|f| s.eq_ignore_ascii_case(f)))),
        };
        if matched { other = other.checked_add(1).ok_or_else(|| invalid_state("attacker count overflow"))?; }
    }
    let toughness = if count == AttackerCount::OtherControlledCreatures { other } else { 0 };
    modify_bound_attacker_dynamic(host, state, catalog, entry, &AmountExpr::Fixed(other), &AmountExpr::Fixed(toughness), &[])
}

pub fn modify_bound_attacker_dynamic(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, power_amount: &AmountExpr, toughness_amount: &AmountExpr, keywords: &[Keyword]) -> Result<bool, Error> {
    if !keywords_unique(keywords) { return Err(invalid_artifact("duplicate keywords in dynamic bound attacker modifier")); }
    let TriggerContext::Attack { attacker, .. } = entry.trigger_context else { return Err(invalid_state("dynamic bound attacker modifier requires an attack trigger context")); };
    if !state.object(attacker).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(false); }
    let power = host.signed_amount(state, catalog, entry, power_amount)?;
    let toughness = if toughness_amount == power_amount { power } else { host.signed_amount(state, catalog, entry, toughness_amount)? };
    let modifier = Modifier { power, toughness, keywords: keywords.to_vec(), ..Default::default() };
    if modifier.is_empty() { return Ok(false); }
    if !modifier.is_valid() { return Err(invalid_artifact("invalid dynamic bound attacker modifier")); }
    apply_eot_modifiers(host, state, catalog, entry, &[attacker], EotPayload::Fixed(&modifier))
}

pub fn modify_source_quantity(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, quantity: &QuantityModifier, keywords: &[Keyword]) -> Result<bool, Error> {
    let Some(source) = host.live_battlefield_source(state, entry) else { return Ok(false); };
    apply_eot_modifiers(host, state, catalog, entry, &[source], EotPayload::Quantity { quantity, keywords })
}

pub fn apply_source_characteristics_until_end_of_turn(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier) -> Result<Option<RegisteredModifierBatch>, Error> {
    if !modifier.is_valid() { return Err(invalid_artifact("invalid source characteristic modifier")); }
    let Some(source) = host.live_battlefield_source(state, entry) else { return Ok(None); };
    register_eot_modifiers(host, state, catalog, entry, &[source], EotPayload::Fixed(modifier))
}

pub fn modify_selection(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, modifier: &Modifier) -> Result<bool, Error> {
    let recipients = if predicate.controller_seat == Some(ControllerSeatBinding::DefendingPlayer) { host.defending_creature_selection(state, catalog, entry, predicate)? }
        else { host.select_battlefield(state, catalog, predicate, context(entry))? };
    apply_eot_modifiers(host, state, catalog, entry, &recipients, EotPayload::Fixed(modifier))
}

pub fn modify_all_matching_permanents_until_end_of_turn(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, modifier: &Modifier) -> Result<Option<RegisteredModifierBatch>, Error> {
    if !modifier.is_valid() { return Err(invalid_artifact("invalid selection characteristic modifier")); }
    let recipients = host.select_battlefield(state, catalog, predicate, context(entry))?;
    if recipients.is_empty() { return Ok(None); }
    register_eot_modifiers(host, state, catalog, entry, &recipients, EotPayload::Fixed(modifier))
}

pub fn modify_all_matching_permanents_dynamic_until_end_of_turn(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, power_amount: &AmountExpr, toughness_amount: &AmountExpr, keywords: &[Keyword]) -> Result<Option<RegisteredModifierBatch>, Error> {
    if !keywords_unique(keywords) { return Err(invalid_artifact("duplicate keywords in dynamic selection modifier")); }
    let power = resolve_amount_delta(host, state, catalog, entry, power_amount)?;
    let toughness = if toughness_amount == power_amount { power } else { resolve_amount_delta(host, state, catalog, entry, toughness_amount)? };
    let modifier = Modifier { power, toughness, keywords: keywords.to_vec(), ..Default::default() };
    if modifier.is_empty() { return Ok(None); }
    if !modifier.is_valid() { return Err(invalid_artifact("invalid dynamic selection modifier")); }
    let recipients = host.select_battlefield(state, catalog, predicate, context(entry))?;
    if recipients.is_empty() { return Ok(None); }
    register_eot_modifiers(host, state, catalog, entry, &recipients, EotPayload::Fixed(&modifier))
}

pub fn tap_and_unattach_enchanted_equipment(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("missing Aura source"))?;
    let host_obj = match state.object(source) {
        Ok(c) if c.zone == Zone::Battlefield && !c.phased_out => match c.attached_to { Some(AttachmentTarget::Object(o)) => Some(o), _ => None },
        _ => host.departure(state, source).filter(|r| r.before.object == source && r.before.origin == Zone::Battlefield).and_then(|r| r.attached_object_before_departure()),
    };
    let Some(host_obj) = host_obj else { return Ok(false) };
    let Ok(card) = state.object(host_obj) else { return Ok(false) };
    if card.zone != Zone::Battlefield || card.phased_out { return Ok(false); }
    let changed = if card.tapped { false } else { !host.commit_ordinary_taps(state, catalog, &[host_obj], true, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?.is_empty() };
    if !host.current_characteristics(state, catalog, host_obj)?.is_some_and(|f| is_live_equipment(&f)) { return Ok(changed); }
    let Some(link) = host.current_object_attachment(state, host_obj)? else { return Ok(changed); };
    commit_equipment_detach(host, state, catalog, entry, link)
}

fn is_live_equipment(facts: &CharacteristicFacts) -> bool {
    facts.zone == Zone::Battlefield && facts.has_type(CardType::Artifact) && !facts.has_type(CardType::Battle) && facts.subtypes.iter().any(|n| n.eq_ignore_ascii_case("equipment"))
}

fn emit_attachment_event(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: EventKind, source: ObjectRef, target_is_player: bool) -> Result<EventId, Error> {
    let event = match cause(entry) { Some(c) => host.emit_caused(state, c, kind), None => host.emit(state, kind) }.map_err(|e| effect_error(entry, e))?;
    host.discover_attachment_changed(state, catalog, event, source, target_is_player).map_err(|e| effect_error(entry, e))?;
    Ok(event)
}

pub fn modify_quantity_selection(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, quantity: &QuantityModifier, keywords: &[Keyword]) -> Result<bool, Error> {
    let recipients = host.select_battlefield(state, catalog, predicate, context(entry))?;
    apply_eot_modifiers(host, state, catalog, entry, &recipients, EotPayload::Quantity { quantity, keywords })
}

pub fn attach_source(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef) -> Result<bool, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("equip resolution lost its source"))?;
    let requirements;
    let purpose = if entry.object.kind == StackKind::ActivatedAbility {
        let ability = host.resolution_ability(catalog, entry)?;
        requirements = host.instruction_target_bindings(catalog, ability, entry)?;
        let slot = entry.object.targets.iter().position(|c| matches!(c, Target::Object { object } if *object == target))
            .ok_or_else(|| invalid_state("equip resolution lost its exact target role"))?;
        let requirement = requirements.get(slot).copied().ok_or_else(|| invalid_state("equip resolution lost its authored target requirement"))?;
        if catalog.schema_version() >= 6 && ability.is_some_and(np_card_program::artifacts::opponent_attachment_activation) {
            AttachmentPurpose::OpponentCreature { activator: entry.object.controller, requirement }
        } else {
            AttachmentPurpose::Equip { activator: entry.object.controller, requirement }
        }
    } else {
        AttachmentPurpose::Effect
    };
    attach_equipment(host, state, catalog, entry, source, target, purpose)
}

pub fn grant_temporary_land_mana(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, grant: TemporaryLandMana) -> Result<super::EffectProgress, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::Spell || !entry.object.targets.is_empty() { return Err(invalid_state("temporary land mana lost its untargeted resolving spell")); }
    let pred = ObjectPredicate { zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController, types_all: vec![CardType::Land], ..Default::default() };
    let members = host.select_battlefield(state, catalog, &pred, context(entry))?;
    if members.is_empty() { return Ok(super::completed(false)); }
    host.add_until_end_of_turn_set(state, catalog, &members, Modifier { granted_abilities: vec![GrantedAbility::TemporaryLandMana { grant }], ..Default::default() })?;
    Ok(super::completed(true))
}

pub fn attach_equipment(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, target: ObjectRef, purpose: AttachmentPurpose<'_>) -> Result<bool, Error> {
    let Some(prepared) = host.prepare_equipment_attachment(state, catalog, source, target, entry, purpose)? else { return Ok(false); };
    let AttachmentTarget::Object(recipient) = prepared.recipient else { return Ok(false); };
    host.attach_to_object_with_effect(state, prepared.source, recipient, prepared.effect).map_err(|e| effect_error(entry, e))?;
    let previous = prepared.previous.and_then(|t| match t { AttachmentTarget::Object(o) => Some(o), _ => None });
    emit_attachment_event(host, state, catalog, entry, EventKind::AttachmentChanged { source: prepared.source, target: recipient, previous }, prepared.source, false)?;
    Ok(true)
}

pub fn attach_target_equipment(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, to_source: bool) -> Result<bool, Error> {
    if entry.object.kind == StackKind::TriggeredAbility {
        if catalog.schema_version() < 6 || entry.paid_cost.is_some() || entry.triggered_target_groups.len() != (if to_source { 1 } else { 2 }) { return Err(invalid_state("invalid grouped Equipment trigger")); }
        for id in 0..entry.triggered_target_groups.len() {
            match host.bound_target_group(entry, id as u16)? { [] => return Ok(false), [Target::Object { .. }] => {}, _ => return Err(invalid_state("invalid Equipment target cardinality")) }
        }
    }
    if catalog.schema_version() < 6 || entry.object.targets.len() != (if to_source { 1 } else { 2 }) { return Err(invalid_state("invalid Equipment attachment frame")); }
    let Some(equipment) = host.legal_bound_object(state, catalog, entry, 0)? else { return Ok(false); };
    let recipient = if to_source { entry.object.source.ok_or_else(|| invalid_state("missing attachment source"))? } else {
        let Some(target) = host.legal_bound_object(state, catalog, entry, 1)? else { return Ok(false); };
        target
    };
    attach_equipment(host, state, catalog, entry, equipment, recipient, AttachmentPurpose::Effect)
}

pub fn attach_target_to_entry(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility || entry.object.source.is_none() || target != 0 || entry.paid_cost.is_some() || entry.triggered_target_groups.len() != 1 { return Err(invalid_state("invalid entry attachment declaration")); }
    let equipment = match host.bound_target_group(entry, u16::from(target))? { [] => return Ok(false), [Target::Object { object }] => *object, _ => return Err(invalid_state("expected up to one Equipment target")) };
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else { return Err(invalid_state("entry attachment lost its arrival context")); };
    if !entry.trigger_occurrence.is_some_and(|r| r.cause == event) || !matches!(host.event_at(state, event).map(|r| &r.kind), Some(EventKind::ZoneChanged { origin, destination: Zone::Battlefield, to: Some(a), entry: Some(f), .. }) if *origin != Zone::Battlefield && *a == subject && f.reference == subject) {
        return Err(invalid_state("entry attachment differs from its committed arrival"));
    }
    attach_equipment(host, state, catalog, entry, equipment, subject, AttachmentPurpose::Effect)
}

pub fn attach_source_to_entry(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("attach_source_to_entry lost its source"))?;
    let entry_obj = match &entry.trigger_context { TriggerContext::Entry { permanent } => *permanent, TriggerContext::SubscribedZone { subject, .. } => *subject, _ => return Ok(false) };
    attach_equipment(host, state, catalog, entry, source, entry_obj, AttachmentPurpose::Effect)
}

pub fn attach_entry_to_target(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef) -> Result<bool, Error> {
    let entry_obj = match &entry.trigger_context { TriggerContext::Entry { permanent } => *permanent, TriggerContext::SubscribedZone { subject, .. } => *subject, _ => return Ok(false) };
    attach_equipment(host, state, catalog, entry, entry_obj, target, AttachmentPurpose::Effect)
}

pub fn unattach_source(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("reconfigure unattach lost its source"))?;
    if entry.object.kind == StackKind::ActivatedAbility && !entry.object.targets.is_empty() { return Err(invalid_state("reconfigure unattach must not carry targets")); }
    let Ok(card) = state.object(source) else { return Ok(false); };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down { return Ok(false); }
    let Some(link) = host.prepare_reconfigure_detach(state, source)? else { return Ok(false); };
    let (Some(sf), Some(rf)) = (host.current_characteristics(state, catalog, source)?, host.current_characteristics(state, catalog, link.recipient)?) else { return Ok(false); };
    if sf.controller != entry.object.controller || !is_live_equipment(&sf) || !rf.has_type(CardType::Creature) { return Ok(false); }
    commit_equipment_detach(host, state, catalog, entry, link)
}

fn commit_equipment_detach(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, link: AttachmentLink) -> Result<bool, Error> {
    if host.detach_object(state, link.source).map_err(|e| effect_error(entry, e))? != Some(AttachmentTarget::Object(link.recipient)) {
        return Err(invalid_state("equipment unattach endpoint changed before commit"));
    }
    emit_attachment_event(host, state, catalog, entry, EventKind::AttachmentChanged { source: link.source, target: link.recipient, previous: Some(link.recipient) }, link.source, false)?;
    Ok(true)
}

pub fn earthbend_target_is_live_land(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<bool, Error> {
    let Ok(card) = state.object(target) else { return Ok(false); };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down { return Ok(false); }
    Ok(host.current_characteristics(state, catalog, target)?.is_some_and(|f| f.has_type(CardType::Land)))
}

pub fn resolve_earthbend_counter_amount(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr) -> Result<u32, Error> {
    u32::try_from(host.magnitude_amount(state, catalog, entry, amount)?).map_err(|_| invalid_state("earthbend counter amount exceeds u32 range"))
}

pub fn place_earthbend_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, count: u32) -> Result<bool, Error> {
    if count == 0 { return Ok(false); }
    let prepared = host.prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg { object: target, counter: CounterKind::PlusOnePlusOne, direction: CounterDirection::Place, amount: count, cause: cause(entry) }], Some(entry.object.controller)).map_err(|e| effect_error(entry, e))?;
    Ok(!host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))?.is_empty())
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn keywords_unique_rejects_duplicates() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn conditional_target_modifier_reads_live_counters_and_enchantment_type() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn modify_source_applies_live_and_skips_departed_source() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn source_and_selection_eot_batches_record_exact_timestamps_and_layers() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn omitted_equipment_group_never_shifts_the_recipient_into_slot_zero() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn unattach_source_validates_ownership_and_emits_attachment_changed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn modifier_layer_steps_and_eot_expiry_track_distinct_subject_and_removals() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn modify_bound_entry_object_targets_distinct_incarnation_and_expires() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn modify_bound_attacker_dynamic_evaluates_query_and_skips_departed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn multiply_stat_delta_handles_positive_zero_negative_and_overflow() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn multiply_stats_applies_independent_layer7c_deltas_and_keywords() {}

}
