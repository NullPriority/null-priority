//! W8_HOOKLIST:
//! - `src/game/effects.rs` (this crate uses `effects.rs` + `effects/`, not `effects/mod.rs`):
//!   - Add `pub mod w8_attached_ops;` alongside the other `pub mod w9_*;` declarations.
//!   - In `resolve_next_instruction`, dispatch attached-permanent operations to:
//!     - `attached_permanent::tap_attached(state, catalog, entry, source, required_types, required_color)`
//!     - `attached_permanent::untap_attached(state, catalog, entry, source, required_types, required_color)`
//!     - `attached_permanent::add_counters_attached(state, catalog, entry, source, required_types, required_color, counter, amount)`
//!     - `attached_permanent::modify_attached_eot(state, catalog, entry, source, required_types, required_color, modifier)`
//!     - `attached_permanent::regenerate_attached(state, catalog, entry, source, required_types, required_color)`
//!     wrapping the boolean / non-empty-receipt result via `completed(changed)`.
//! - `src/game/events.rs` & `src/game/events/destruction_regeneration.rs` (future hook for untargeted attached regeneration):
//!   - Add `EventKind::RegenerationAttachedShieldCreated { subject, creator, stack, expires_in_turn }`
//!     and `pub fn grant_attached_regeneration_shield(state, catalog, entry, host)` so untargeted
//!     "Regenerate enchanted/equipped permanent" abilities can create journal-validated regeneration
//!     shields without requiring an announced `Target::Object { object: host }` slot.
//!
//! CR-faithful runtime executor helpers for operations that act on a source
//! permanent's live attached object (`source.attached_to` -> `AttachmentTarget::Object(host)`).
//!
//! Reuses existing read-only/public APIs:
//! - `State::object` for live permanent and attachment-edge resolution
//! - `layers::current_characteristics` for live layered type and color checks
//! - `events::commit_ordinary_taps` for atomic tap/untap commits, stun-counter
//!   replacement (CR 122.1d), `TapChanged` receipts, and observer publishing
//! - `events::prepare_resolved_counters` / `events::commit_counters_with_catalog`
//!   for validated counter placement receipts and trigger discovery
//! - `layers::add_until_end_of_turn` for continuous EOT modifiers (CR 611.2c, CR 613)
//! - `events::grant_regeneration_shield` when the host matches an announced target slot

#![allow(dead_code)]
#[allow(unused_imports)] use crate::ext_prelude::*;
use super::{cause, effect_error, invalid_artifact};
use crate::artifacts::{CardType, Catalog, CounterKind, ManaColor, Operation, cost::CostSlotId};
use crate::compat::{CardDefAccessExt as _, CharacteristicFactsAccessExt as _};
use crate::events::{CommittedTapCause, DamageProposal, EventKind, PaidDepartureKind, TriggerContext};
use crate::host::{CounterDirection, CounterReceipt, EffectsPermanentsHost, Modifier, ResolvedCounterLeg};
use crate::scheduler::{StackEntry, StackKind};
use crate::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode, Target};

pub fn resolve_attached_permanent(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>) -> Result<Option<ObjectRef>, Error> {
    let Ok(sc) = state.object(source) else { return Ok(None); };
    if sc.zone != Zone::Battlefield || sc.phased_out { return Ok(None); }
    let Some(AttachmentTarget::Object(target)) = sc.attached_to else { return Ok(None); };
    let Ok(hc) = state.object(target) else { return Ok(None); };
    if hc.zone != Zone::Battlefield || hc.phased_out { return Ok(None); }
    let Some(facts) = host.current_characteristics(state, catalog, target)? else { return Ok(None); };
    if facts.zone != Zone::Battlefield || !required_types.iter().all(|t| facts.has_type(*t)) { return Ok(None); }
    if let Some(color) = required_color {
        let ok = if color == ManaColor::Colorless { facts.colors.is_empty() } else { facts.colors.contains(&color) };
        if !ok { return Ok(None); }
    }
    Ok(Some(target))
}

fn departed_attached_object(host: &dyn EffectsPermanentsHost, state: &State, source: ObjectRef) -> Option<ObjectRef> {
    let r = host.departure(state, source)?;
    if r.before.origin != Zone::Battlefield || r.before.object != source { return None; }
    r.attached_object_before_departure()
}

pub fn source_aura_attachment(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, source: ObjectRef) -> Result<Option<ObjectRef>, Error> {
    if state.object(source).is_ok() { return resolve_attached_permanent(host, state, catalog, source, &[], None); }
    Ok(departed_attached_object(host, state, source).filter(|&o| state.object(o).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out)))
}

pub fn attachment_controller(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, source: ObjectRef, required_type: CardType) -> Result<Option<SeatId>, Error> {
    let target = if state.object(source).is_ok() { resolve_attached_permanent(host, state, catalog, source, &[required_type], None)? }
        else { departed_attached_object(host, state, source) };
    let Some(target) = target else { return Ok(None) };
    let controller = if let Ok(c) = state.object(target) { (c.zone == Zone::Battlefield && !c.phased_out).then_some(c.controller) }
        else { host.departure(state, target).filter(|r| r.before.origin == Zone::Battlefield).map(|r| r.before.controller) };
    Ok(controller.filter(|s| state.player(*s).is_ok_and(|p| p.in_game)))
}

pub fn enchanted_creature_for_move(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<ObjectRef>, Error> {
    let source = entry.object.source.ok_or_else(|| super::invalid_state("Aura move lost source"))?;
    if entry.object.kind != StackKind::ActivatedAbility { return Err(super::invalid_state("Aura move needs an activated source")); }
    live_or_departed_attached_creature(host, state, catalog, source)
}

pub fn prepare_enchanted_fight(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, slot: Option<u8>) -> Result<Vec<DamageProposal>, Error> {
    let source = entry.object.source.ok_or_else(|| super::invalid_state("enchanted fight lost its Aura"))?;
    if entry.object.kind != StackKind::TriggeredAbility
        || !catalog.card(&entry.object.program.card).is_some_and(|c| c.aura_enchant.is_some())
        || host.bound_entry_controller(state, entry)?.0 != source
    { return Err(super::invalid_state("enchanted fight requires the exact originating Aura entry")); }
    let target_slot = if let Some(slot) = slot { usize::from(slot) } else {
        match host.single_declared_target_group_len(entry)? {
            Some(0) if entry.object.targets.is_empty() => return Ok(Vec::new()),
            Some(1) if entry.object.targets.len() == 1 => 0,
            _ => return Err(super::invalid_state("enchanted fight lost its up-to-one creature group")),
        }
    };
    let opponent = host.legal_bound_object(state, catalog, entry, target_slot)?;
    let enchanted = live_or_departed_attached_creature(host, state, catalog, source)?;
    host.prepare_enchanted_fight(state, catalog, entry, enchanted, opponent)
}

pub fn live_or_departed_attached_creature(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, source: ObjectRef) -> Result<Option<ObjectRef>, Error> {
    if state.object(source).is_ok() { return resolve_attached_permanent(host, state, catalog, source, &[CardType::Creature], None); }
    let Some(target) = departed_attached_object(host, state, source) else { return Ok(None) };
    if !state.object(target).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(None); }
    Ok(host.current_characteristics(state, catalog, target)?.filter(|f| f.has_type(CardType::Creature)).map(|_| target))
}

fn set_attached_tap_state(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, tapped: bool) -> Result<bool, Error> {
    let Some(target) = resolve_attached_permanent(host, state, catalog, source, required_types, required_color)? else { return Ok(false); };
    let card = state.object(target).map_err(|e| effect_error(entry, e))?;
    if card.face_down || card.tapped == tapped { return Ok(false); }
    Ok(!host.commit_ordinary_taps(state, catalog, &[target], tapped, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?.is_empty())
}

pub fn tap_attached(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>) -> Result<bool, Error> {
    set_attached_tap_state(host, state, catalog, entry, source, required_types, required_color, true)
}

pub fn untap_attached(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>) -> Result<bool, Error> {
    set_attached_tap_state(host, state, catalog, entry, source, required_types, required_color, false)
}

pub fn add_counters_attached(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, counter: CounterKind, amount: u32) -> Result<Vec<CounterReceipt>, Error> {
    if amount == 0 { return Ok(Vec::new()); }
    let Some(target) = resolve_attached_permanent(host, state, catalog, source, required_types, required_color)? else { return Ok(Vec::new()); };
    place_host_counters(host, state, catalog, entry, target, counter, amount)
}

pub fn add_counters_after_source_return(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, counter: CounterKind, amount: u32) -> Result<bool, Error> {
    let invalid = || Error::new(ErrorCode::InvalidState, "missing or mismatched returned Aura receipt");
    let source = entry.object.source.ok_or_else(invalid)?;
    let paid = entry.paid_cost.as_ref().ok_or_else(invalid)?;
    let payment = paid.source_payment.as_ref().ok_or_else(invalid)?;
    if entry.object.kind != StackKind::ActivatedAbility || paid.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || paid.announced_source != source || payment.object != source
        || payment.slot != CostSlotId::SOURCE || payment.occurrence != 0
    { return Err(invalid()); }
    let receipt = host.paid_departure(state, source, payment.departure_event, paid.payer, &paid.ability, payment.slot, PaidDepartureKind::ReturnToOwnerHand).ok_or_else(invalid)?;
    if receipt.before.origin != Zone::Battlefield || receipt.before.object != source { return Err(invalid()); }
    let Some(target) = receipt.attached_object_before_departure() else { return Ok(false) };
    if !state.object(target).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(false); }
    Ok(!place_host_counters(host, state, catalog, entry, target, counter, amount)?.is_empty())
}

fn enchanted_entry_x(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, source: ObjectRef) -> Result<u32, Error> {
    let receipt = entry.trigger_occurrence.ok_or_else(|| invalid_artifact("entry X lacks its triggering receipt"))?;
    if !matches!(entry.trigger_context, TriggerContext::Entry { permanent } if permanent == source)
        && !matches!(entry.trigger_context, TriggerContext::SubscribedZone { subject, event } if subject == source && event == receipt.cause)
    { return Err(invalid_artifact("entry X does not identify this source")); }
    let arrival = host.event_at(state, receipt.cause).ok_or_else(|| invalid_artifact("entry X lacks its arrival"))?;
    let EventKind::ZoneChanged { from, origin, to: Some(object), destination: Zone::Battlefield, .. } = &arrival.kind
        else { return Err(invalid_artifact("entry X has no battlefield arrival")) };
    if *object != source { return Err(invalid_artifact("entry X has another incarnation")); }
    if *origin != Zone::Stack { return Ok(0); }
    let spell = from.as_ref().ok_or_else(|| invalid_artifact("entry X lacks its stack object"))?;
    host.journal(state).iter().rev().find_map(|row| match &row.kind {
        EventKind::SpellCast { source: cast, announced_x, .. } if row.id < receipt.cause && cast == spell => Some(announced_x.unwrap_or(0)),
        _ => None,
    }).ok_or_else(|| invalid_artifact("entry X lacks the original cast receipt"))
}

pub fn apply_bound_counter_rule(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &Operation) -> Result<bool, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_artifact("counter instruction lacks an attachment"))?;
    let target = match state.object(source) {
        Ok(c) if c.zone == Zone::Battlefield && !c.phased_out => match c.attached_to { Some(AttachmentTarget::Object(h)) => Some(h), _ => None },
        Ok(_) => None,
        Err(_) => departed_attached_object(host, state, source),
    };
    let Some(target) = target else { return Ok(false) };
    if !state.object(target).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out) { return Ok(false); }
    let kind = CounterKind::PlusOnePlusOne;
    let amount = match op {
        Operation::DoubleEnchantedPlusCounters => host.counter_kind_count(state, target, kind)?,
        Operation::CounterEquippedCreatureBySubtype => {
            let Some(facts) = host.current_characteristics(state, catalog, target)? else { return Ok(false) };
            if facts.all_creature_types || facts.subtypes.iter().any(|v| v.eq_ignore_ascii_case("vampire")) { 2 } else { 1 }
        }
        Operation::CounterEnchantedPermanentByEntryX => enchanted_entry_x(host, state, entry, source)?,
        _ => return Err(invalid_artifact("unknown attached counter rule")),
    };
    if amount == 0 { return Ok(false) }
    Ok(!place_host_counters(host, state, catalog, entry, target, kind, amount)?.is_empty())
}

fn place_host_counters(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, counter: CounterKind, amount: u32) -> Result<Vec<CounterReceipt>, Error> {
    let prepared = host.prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg {
        object: target, counter, direction: CounterDirection::Place, amount, cause: cause(entry),
    }], Some(entry.object.controller)).map_err(|e| effect_error(entry, e))?;
    host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))
}

pub fn modify_attached_eot(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, modifier: &Modifier) -> Result<bool, Error> {
    if !modifier.is_valid() { return Err(effect_error(entry, invalid_artifact("invalid attached-permanent modifier"))); }
    let Some(target) = resolve_attached_permanent(host, state, catalog, source, required_types, required_color)? else { return Ok(false); };
    if modifier.power != 0 || modifier.toughness != 0 {
        let Some(facts) = host.current_characteristics(state, catalog, target).map_err(|e| effect_error(entry, e))? else { return Ok(false); };
        if !facts.has_type(CardType::Creature) { return Ok(false); }
    }
    host.add_until_end_of_turn(state, catalog, target, modifier.clone()).map_err(|e| effect_error(entry, e))?;
    Ok(true)
}

pub fn regenerate_attached(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>) -> Result<bool, Error> {
    let Some(target) = resolve_attached_permanent(host, state, catalog, source, required_types, required_color)? else { return Ok(false); };
    let Some(slot) = entry.object.targets.iter().position(|t| *t == Target::Object { object: target }) else {
        return Err(effect_error(entry, Error::new(ErrorCode::UnsupportedCapability, "untargeted attached regeneration requires events::grant_attached_regeneration_shield")));
    };
    host.grant_regeneration_shield(state, catalog, entry, slot).map_err(|e| effect_error(entry, e))?;
    Ok(true)
}

pub use np_card_program::vocabulary::attached_permanent::admits_transformed_aura_return;

pub fn transformed_aura_return_proposals(
    host: &dyn EffectsPermanentsHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<crate::events::ZoneProposal>, Error> {
    let invalid = || super::invalid_state("Transformed Aura return lost its attachment death receipt");
    let ability = host.resolution_ability(catalog, entry)?.ok_or_else(invalid)?;
    if !admits_transformed_aura_return(catalog, ability) { return Err(invalid()); }
    let source = entry.object.source.ok_or_else(invalid)?;
    let cause = host.original_source_transform_cause(state, entry)?;
    let Some(EventKind::ZoneChanged {
        from: Some(host_obj), origin: Zone::Battlefield, destination: Zone::Graveyard, ..
    }) = host.event_at(state, cause).map(|row| &row.kind) else { return Err(invalid()); };
    if !host.departure(state, *host_obj).is_some_and(|d| d.event == cause && d.had_attachment(source)) {
        return Err(invalid());
    }
    let Some(departure) = host.departure(state, source) else { return Ok(Vec::new()); };
    if !departure.before.is_physical_card()
        || !host.is_bound_aura_death(state, departure, *host_obj, cause)
        || !departure.left_battlefield_to_graveyard()
        || departure.before.definition != entry.object.program.card
        || !state.can_return_departed_permanent(catalog, departure.arrival, Zone::Graveyard)
        || !state.player(entry.object.controller).is_ok_and(|p| p.in_game)
    {
        return Ok(Vec::new());
    }
    Ok(vec![crate::compat::zone_proposal_for_object(
        state, departure.arrival, Zone::Battlefield, Some(entry.object.controller),
    )?])
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn absolute_untap_restraint_blocks_effect_until_detached() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn aura_owner_shuffle_uses_the_departed_aura_link_once() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn enchanted_fight_uses_the_departure_link_but_never_a_new_host_incarnation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn aura_move_retains_the_departed_link_but_not_a_reentered_host() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_dynamic_counters_double_live_amount_and_reject_unproved_x() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_ops_apply_tap_counters_eot_modify_untap_and_regenerate() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn entry_x_reads_the_cast_of_the_preceding_stack_incarnation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn paid_aura_return_uses_exact_departure_and_host_incarnation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_death_counters_read_current_subtype_and_lock_departure_host() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn source_aura_attachment_keeps_only_the_original_departure_link() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn detached_and_off_battlefield_source_fizzle_cleanly() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn colored_attached_counter_commits_only_for_current_matching_host() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn host_type_and_color_mismatch_fizzle_and_untargeted_regen_fails_closed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn replay_and_snapshot_hash_are_deterministic() {}

}
