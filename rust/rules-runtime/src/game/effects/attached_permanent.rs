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

use super::{cause, effect_error, invalid_artifact};
use crate::game::artifacts::{CardType, Catalog, CounterKind, ManaColor};
use crate::game::events::{
    self, CommittedTapCause, CounterDirection, CounterReceipt, ResolvedCounterLeg,
};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::StackEntry;
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};

/// Resolve the live battlefield permanent currently attached to by `source`.
///
/// Fizzles cleanly to `Ok(None)` if:
/// - `source` is stale, unknown, phased out, or no longer on the battlefield
/// - `source.attached_to` is `None` or points to a player (`AttachmentTarget::Player`)
/// - the attached host object is stale, unknown, phased out, or off the battlefield
/// - live layered characteristics for the host are unavailable
/// - the host no longer has all `required_types`
/// - `required_color` is `Some(color)` and the host no longer matches `color`
///   (`ManaColor::Colorless` matches when `facts.colors.is_empty()`; chromatic
///   colors match when `facts.colors.contains(&color)`)
pub fn resolve_attached_permanent(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<Option<ObjectRef>, Error> {
    let Ok(source_card) = state.object(source) else {
        return Ok(None);
    };
    if source_card.zone != Zone::Battlefield || source_card.phased_out {
        return Ok(None);
    }
    let Some(AttachmentTarget::Object(host)) = source_card.attached_to else {
        return Ok(None);
    };
    let Ok(host_card) = state.object(host) else {
        return Ok(None);
    };
    if host_card.zone != Zone::Battlefield || host_card.phased_out {
        return Ok(None);
    }
    let Some(facts) = layers::current_characteristics(state, catalog, host)? else {
        return Ok(None);
    };
    if facts.zone != Zone::Battlefield {
        return Ok(None);
    }
    if !required_types
        .iter()
        .all(|card_type| facts.has_type(*card_type))
    {
        return Ok(None);
    }
    if let Some(color) = required_color {
        let color_matches = if color == ManaColor::Colorless {
            facts.colors.is_empty()
        } else {
            facts.colors.contains(&color)
        };
        if !color_matches {
            return Ok(None);
        }
    }
    Ok(Some(host))
}

/// For a reference to the source Aura's enchanted permanent, use its latest
/// link while present or the committed link for the exact departed incarnation.
pub(super) fn source_aura_attachment(
    state: &State, catalog: &Catalog, source: ObjectRef,
) -> Result<Option<ObjectRef>, Error> {
    if state.object(source).is_ok() {
        return resolve_attached_permanent(state, catalog, source, &[], None);
    }
    let Some(receipt) = events::departure(state, source).filter(|receipt|
        receipt.before.origin == Zone::Battlefield && receipt.before.object == source)
    else { return Ok(None); };
    Ok(receipt.attached_object_before_departure().filter(|&object| state.object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)))
}

/// Read the linked permanent's controller, using only the exact Aura incarnation's retained link.
pub(super) fn attachment_controller(
    state: &State, catalog: &Catalog, source: ObjectRef, required_type: CardType,
) -> Result<Option<SeatId>, Error> {
    let host = if state.object(source).is_ok() {
        resolve_attached_permanent(state, catalog, source, &[required_type], None)?
    } else {
        events::departure(state, source)
            .filter(|receipt| receipt.before.origin == Zone::Battlefield && receipt.before.object == source)
            .and_then(|receipt| receipt.attached_object_before_departure())
    };
    let Some(host) = host else { return Ok(None) };
    let controller = if let Ok(card) = state.object(host) {
        (card.zone == Zone::Battlefield && !card.phased_out).then_some(card.controller)
    } else {
        events::departure(state, host).filter(|receipt| receipt.before.origin == Zone::Battlefield)
            .map(|receipt| receipt.before.controller)
    };
    Ok(controller.filter(|seat| state.player(*seat).is_ok_and(|player| player.in_game)))
}

/// A live Aura uses its current link. After departure use only the
/// pre-departure attachment of the exact activated source incarnation.
pub(super) fn enchanted_creature_for_move(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<ObjectRef>, Error> {
    let source = entry.object.source.ok_or_else(|| super::invalid_state("Aura move lost source"))?;
    if entry.object.kind != crate::game::scheduler::StackKind::ActivatedAbility {
        return Err(super::invalid_state("Aura move needs an activated source"));
    }
    live_or_departed_attached_creature(state, catalog, source)
}

pub(super) fn prepare_enchanted_fight(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: Option<u8>,
) -> Result<Vec<events::DamageProposal>, Error> {
    let source = entry.object.source.ok_or_else(|| super::invalid_state("enchanted fight lost its Aura"))?;
    if entry.object.kind != crate::game::scheduler::StackKind::TriggeredAbility
        || !catalog.card(&entry.object.program.card).is_some_and(|card| card.aura_enchant.is_some())
        || super::bindings::bound_entry_controller(state, entry)?.0 != source
    {
        return Err(super::invalid_state("enchanted fight requires the exact originating Aura entry"));
    }
    let target_slot = if let Some(slot) = slot {
        usize::from(slot)
    } else {
        match super::single_declared_target_group_len(entry)? {
            Some(0) if entry.object.targets.is_empty() => return Ok(Vec::new()),
            Some(1) if entry.object.targets.len() == 1 => 0,
            _ => return Err(super::invalid_state("enchanted fight lost its up-to-one creature group")),
        }
    };
    let opponent = super::bindings::legal_bound_object(state, catalog, entry, target_slot)?;
    let enchanted = live_or_departed_attached_creature(state, catalog, source)?;
    crate::game::combat::creature_damage::prepare_creature_damage(
        state, catalog, enchanted, opponent,
        crate::game::combat::creature_damage::CreatureDamageMode::Fight,
    )
}

pub(super) fn live_or_departed_attached_creature(
    state: &State, catalog: &Catalog, source: ObjectRef,
) -> Result<Option<ObjectRef>, Error> {
    if state.object(source).is_ok() {
        return resolve_attached_permanent(state, catalog, source, &[CardType::Creature], None);
    }
    let Some(receipt) = events::departure(state, source) else { return Ok(None) };
    if receipt.before.origin != Zone::Battlefield || receipt.before.object != source {
        return Ok(None);
    }
    let Some(host) = receipt.attached_object_before_departure() else { return Ok(None) };
    if !state.object(host).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        return Ok(None);
    }
    Ok(layers::current_characteristics(state, catalog, host)?
        .filter(|facts| facts.has_type(CardType::Creature)).map(|_| host))
}

fn set_attached_tap_state(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
    tapped: bool,
) -> Result<bool, Error> {
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(false);
    };
    let card = state
        .object(host)
        .map_err(|error| effect_error(entry, error))?;
    if card.face_down || card.tapped == tapped {
        return Ok(false);
    }
    let emitted = events::commit_ordinary_taps(
        state,
        catalog,
        &[host],
        tapped,
        CommittedTapCause::Effect,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(!emitted.is_empty())
}

/// Tap the live permanent attached to by `source` through
/// `events::commit_ordinary_taps`. Returns `Ok(false)` on fizzle or no-op.
pub fn tap_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<bool, Error> {
    set_attached_tap_state(
        state,
        catalog,
        entry,
        source,
        required_types,
        required_color,
        true,
    )
}

/// Untap the live permanent attached to by `source` through
/// `events::commit_ordinary_taps` (preserving CR 122.1d stun-counter
/// replacement). Returns `Ok(false)` on fizzle or no-op.
pub fn untap_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<bool, Error> {
    set_attached_tap_state(
        state,
        catalog,
        entry,
        source,
        required_types,
        required_color,
        false,
    )
}

/// Place `amount` counters of `counter` on the live permanent attached to by
/// `source`, committing through `events::prepare_resolved_counters` and
/// `events::commit_counters_with_catalog`.
///
/// Under CR 614.6 / CR 122.6, `amount == 0` is a no-op returning `Ok(vec![])`.
pub fn add_counters_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
    counter: CounterKind,
    amount: u32,
) -> Result<Vec<CounterReceipt>, Error> {
    if amount == 0 {
        return Ok(Vec::new());
    }
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(Vec::new());
    };
    place_host_counters(state, catalog, entry, host, counter, amount)
}

/// A paid return has already detached the Aura. Only its paid departure
/// records which incarnation was enchanted immediately before payment.
pub(super) fn add_counters_after_source_return(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    counter: CounterKind,
    amount: u32,
) -> Result<bool, Error> {
    use crate::game::artifacts::cost::CostSlotId;
    use crate::game::scheduler::StackKind;
    let invalid = || Error::new(ErrorCode::InvalidState, "missing or mismatched returned Aura receipt");
    let source = entry.object.source.ok_or_else(invalid)?;
    let paid = entry.paid_cost.as_ref().ok_or_else(invalid)?;
    let payment = paid.source_payment.as_ref().ok_or_else(invalid)?;
    if entry.object.kind != StackKind::ActivatedAbility
        || paid.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || paid.announced_source != source || payment.object != source
        || payment.slot != CostSlotId::SOURCE || payment.occurrence != 0
    {
        return Err(invalid());
    }
    let receipt = events::paid_departure(
        state, source, payment.departure_event, paid.payer, &paid.ability,
        payment.slot, events::PaidDepartureKind::ReturnToOwnerHand,
    ).map_err(|error| effect_error(entry, error))?;
    if receipt.before.origin != Zone::Battlefield || receipt.before.object != source {
        return Err(invalid());
    }
    let Some(host) = receipt.attached_object_before_departure() else { return Ok(false) };
    if !state.object(host).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        return Ok(false);
    }
    Ok(!place_host_counters(state, catalog, entry, host, counter, amount)?.is_empty())
}

fn enchanted_entry_x(state: &State, entry: &StackEntry, source: ObjectRef) -> Result<u32, Error> {
    use events::{EventKind, TriggerContext};
    let receipt = entry.trigger_occurrence
        .ok_or_else(|| invalid_artifact("entry X lacks its triggering receipt"))?;
    if !matches!(entry.trigger_context, TriggerContext::Entry { permanent } if permanent == source)
        && !matches!(entry.trigger_context, TriggerContext::SubscribedZone { subject, event }
            if subject == source && event == receipt.cause)
    {
        return Err(invalid_artifact("entry X does not identify this source"));
    }
    let arrival = events::event_at(state,receipt.cause)
        .ok_or_else(|| invalid_artifact("entry X lacks its arrival"))?;
    let EventKind::ZoneChanged { from, origin, to:Some(object), destination:Zone::Battlefield, .. } = &arrival.kind
        else { return Err(invalid_artifact("entry X has no battlefield arrival")) };
    if *object != source {
        return Err(invalid_artifact("entry X has another incarnation"));
    }
    // A permanent put onto the battlefield without being cast has X = 0.
    if *origin != Zone::Stack { return Ok(0); }
    let spell = from.as_ref().ok_or_else(|| invalid_artifact("entry X lacks its stack object"))?;
    let cast = events::journal(state).iter().rev().find_map(|row| match &row.kind {
        EventKind::SpellCast {source:cast, announced_x,..}
            if row.id < receipt.cause && cast == spell => Some(announced_x.unwrap_or(0)),
        _ => None,
    });
    cast.ok_or_else(|| invalid_artifact("entry X lacks the original cast receipt"))
}

pub(super) fn apply_bound_counter_rule(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &crate::game::artifacts::Operation,
) -> Result<bool, Error> {
    use crate::game::artifacts::Operation;
    let source = entry.object.source.ok_or_else(|| invalid_artifact("counter instruction lacks an attachment"))?;
    // Use the current link even after a move between hosts. Only a departed
    // attachment may use the link sealed before that incarnation left.
    let host = match state.object(source) {
        Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => match card.attached_to {
            Some(AttachmentTarget::Object(host)) => Some(host),
            _ => None,
        },
        Ok(_) => None,
        Err(_) => events::departure(state,source)
            .filter(|receipt| receipt.before.origin == Zone::Battlefield)
            .and_then(|receipt| receipt.attached_object_before_departure()),
    };
    let Some(host) = host else { return Ok(false) };
    if !state.object(host).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        return Ok(false);
    }
    let kind = CounterKind::PlusOnePlusOne;
    let amount = match op {
        Operation::DoubleEnchantedPlusCounters => state.counter_kind_count(host,kind)?,
        Operation::CounterEquippedCreatureBySubtype => {
            let Some(facts) = layers::current_characteristics(state,catalog,host)? else { return Ok(false) };
            if facts.all_creature_types || facts.subtypes.iter().any(|v| v.eq_ignore_ascii_case("vampire")) {
                2
            } else { 1 }
        }
        Operation::CounterEnchantedPermanentByEntryX => enchanted_entry_x(state,entry,source)?,
        _ => return Err(invalid_artifact("unknown attached counter rule")),
    };
    if amount == 0 { return Ok(false) }
    Ok(!place_host_counters(state,catalog,entry,host,kind,amount)?.is_empty())
}

fn place_host_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    host: ObjectRef,
    counter: CounterKind,
    amount: u32,
) -> Result<Vec<CounterReceipt>, Error> {
    let prepared = events::prepare_resolved_counters_with_actor(
        state,
        vec![ResolvedCounterLeg {
            object: host,
            counter,
            direction: CounterDirection::Place,
            amount,
            cause: cause(entry),
        }],
        Some(entry.object.controller),
    )
    .map_err(|error| effect_error(entry, error))?;
    events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))
}

/// Register a continuous until-end-of-turn modifier on the live permanent
/// attached to by `source` through `layers::add_until_end_of_turn`.
///
/// Validates `modifier` upfront even when resolution fizzles. If `modifier`
/// changes power or toughness and the live host is no longer a creature,
/// fizzles cleanly to `Ok(false)`.
pub fn modify_attached_eot(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
    modifier: &Modifier,
) -> Result<bool, Error> {
    if !modifier.is_valid() {
        return Err(effect_error(
            entry,
            invalid_artifact("invalid attached-permanent modifier"),
        ));
    }
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(false);
    };
    if modifier.power != 0 || modifier.toughness != 0 {
        let Some(facts) = layers::current_characteristics(state, catalog, host)
            .map_err(|error| effect_error(entry, error))?
        else {
            return Ok(false);
        };
        if !facts.has_type(CardType::Creature) {
            return Ok(false);
        }
    }
    layers::add_until_end_of_turn(state, catalog, host, modifier.clone())
        .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// Grant a regeneration shield to the live permanent attached to by `source`.
///
/// Fizzles cleanly to `Ok(false)` when `source` is detached, off the
/// battlefield, or the host no longer satisfies `required_types` /
/// `required_color`.
///
/// When `entry.object.targets` carries an announced `Target::Object { object }`
/// slot matching the resolved host, delegates directly to
/// `events::grant_regeneration_shield` so journal validation passes unmodified.
/// Untargeted attached regeneration requires the new receipt variant noted in
/// `W8_HOOKLIST` and fails closed with `ErrorCode::UnsupportedCapability` rather
/// than forging a shield receipt.
pub fn regenerate_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<bool, Error> {
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(false);
    };
    let Some(slot) = entry
        .object
        .targets
        .iter()
        .position(|target| *target == Target::Object { object: host })
    else {
        return Err(effect_error(
            entry,
            Error::new(
                ErrorCode::UnsupportedCapability,
                "untargeted attached regeneration requires events::grant_attached_regeneration_shield",
            ),
        ));
    };
    events::grant_regeneration_shield(state, catalog, entry, slot)
        .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
        ActivationTiming, AuraEnchant, CardDefinition, CardProvenance, Keyword, ManaCost,
        ManaOutput, ObjectPredicate, Operation, TargetRequirement, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::{EventId, EventKind};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId};
    use ring::digest::{SHA256, digest};

    const ACTOR: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const CREATURE_ID: &str = "36000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "36000000-0000-0000-0000-000000000002";
    const AURA_ID: &str = "36000000-0000-0000-0000-000000000003";
    const REGEN_ABILITY_ID: &str = "36000000-0000-0000-0000-000000000003:regen";

    fn card_def(id: &str, name: &str, card_type: CardType) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let is_land = card_type == CardType::Land;
        let is_aura = id == AURA_ID;
        let pin = "3".repeat(64);
        let aura_enchant = is_aura.then(|| AuraEnchant {
            ability: format!("{AURA_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        });
        let abilities = if is_aura {
            let spell_target = aura_enchant
                .as_ref()
                .expect("aura enchant declaration")
                .target_requirement();
            vec![
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![spell_target],
                    instructions: vec![],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: REGEN_ABILITY_ID.into(),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: Default::default(),
                            spend_restriction: None,
                            requirements: Default::default(),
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
                            result: ActivationResult::Stack,
                        },
                    },
                    targets: vec![TargetRequirement::Creature],
                    instructions: vec![Operation::Regenerate { target: 0 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ]
        } else if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: Default::default(),
                        spend_restriction: None,
                        requirements: Default::default(),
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([
                            0, 0, 0, 0, 0, 1,
                        ])),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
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
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: is_land,
            token: false,
            subtypes: if is_aura {
                vec!["aura".into()]
            } else {
                vec![]
            },
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_creature {
                vec![ManaColor::Green]
            } else {
                vec![]
            },
            color_identity: if is_creature {
                vec![ManaColor::Green]
            } else {
                vec![]
            },
            mana_cost: if is_creature {
                Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                })
            } else if is_aura {
                Some(ManaCost {
                    generic: 1,
                    colored: [0; 6],
                })
            } else {
                None
            },
            aura_enchant,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup() -> (Catalog, State, ObjectRef, ObjectRef) {
        setup_with_aura(card_def(AURA_ID, "Attached Test Aura", CardType::Enchantment))
    }

    #[test]
    fn absolute_untap_restraint_blocks_effect_until_detached() {
        use crate::game::artifacts::{UntapStepRule, UntapStepRuleKind, fixture_ability};
        let mut aura = card_def(AURA_ID, "Attached Test Aura", CardType::Enchantment);
        aura.abilities.push(fixture_ability(
            format!("{AURA_ID}:restraint"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::ProhibitAttachedCreatureAlways),
            },
            vec![], vec![],
        ));
        let (catalog, mut state, aura, host) = setup_with_aura(aura);
        state.set_tapped(host, true).unwrap();
        assert!(events::attached_untap_prohibited(&state, &catalog, host).unwrap());
        assert!(events::commit_ordinary_tap(
            &mut state, &catalog, host, false, CommittedTapCause::Effect
        ).unwrap().is_none());
        assert!(state.object(host).unwrap().tapped);
        state.detach(aura).unwrap();
        assert!(!events::attached_untap_prohibited(&state, &catalog, host).unwrap());
        assert!(events::commit_ordinary_tap(
            &mut state, &catalog, host, false, CommittedTapCause::Effect
        ).unwrap().is_some());
    }

    fn setup_with_aura(aura_definition: CardDefinition) -> (Catalog, State, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(CREATURE_ID, "Attached Host Bear", CardType::Creature),
                card_def(LAND_ID, "Attached Host Land", CardType::Land),
                aura_definition,
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-w8-attached-ops".into(),
                seed: 36,
                first_player: ACTOR,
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
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: ACTOR,
                        controller: ACTOR,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: AURA_ID.into(),
                        owner: ACTOR,
                        controller: ACTOR,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs = state
            .objects_in(ACTOR, Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect::<Vec<_>>();
        let (host, aura) = (refs[0], refs[1]);
        state.attach_to_object(aura, host).unwrap();
        (catalog, state, aura, host)
    }

    fn make_entry(
        source: ObjectRef,
        ability: Option<&str>,
        targets: Vec<Target>,
        action_announcement: Option<EventId>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: ACTOR,
                kind: StackKind::ActivatedAbility,
                source: Some(source),
                program: ProgramRef {
                    card: AURA_ID.into(),
                    ability: ability.map(str::to_owned),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn snapshot_sha256(state: &State, catalog: &Catalog) -> Vec<u8> {
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        digest(&SHA256, &bytes).as_ref().to_vec()
    }

    #[test]
    fn aura_owner_shuffle_uses_the_departed_aura_link_once() {
        use crate::game::artifacts::instruction_path::InstructionPath;
        use crate::game::state::LibraryPosition;
        let mut aura_definition = card_def(AURA_ID, "Attached Test Aura", CardType::Enchantment);
        let activation = &mut aura_definition.abilities[1];
        activation.targets.clear();
        let operation = Operation::MoveEnchantedCreature {
            destination: Zone::Library,
            position: Some(LibraryPosition::Shuffle),
        };
        activation.instructions = vec![operation.clone()];
        let (catalog, mut state, aura, host) = setup_with_aura(aura_definition);
        let entry = make_entry(aura, Some(REGEN_ABILITY_ID), vec![], None);
        let remove = events::ZoneProposal::for_object(&state, aura, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, remove).unwrap();

        super::super::start_zone_change(
            &mut state, &catalog, &entry, &operation, None, &InstructionPath::flat(0).unwrap(),
        ).unwrap();
        assert_eq!(state.card(host.id).unwrap().zone, Zone::Library);
        assert_eq!(events::journal(&state).iter()
            .filter(|event| matches!(event.kind, EventKind::LibraryShuffled { .. }))
            .count(), 1);
    }

    #[test]
    fn enchanted_fight_uses_the_departure_link_but_never_a_new_host_incarnation() {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement, TriggerEvent, fixture_ability};
        use crate::game::events::{TriggerContext, TriggerId, TriggerReceiptId};
        let mut aura_definition=card_def(AURA_ID,"Attached Test Aura",CardType::Enchantment);
        let ability=format!("{AURA_ID}:fight");
        aura_definition.abilities.push(fixture_ability(ability.clone(),AbilityKind::Triggered {
            event:TriggerEvent::SelfEnteredBattlefield,
        },vec![TargetRequirement::Object { predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],types_any:vec![CardType::Creature],
            controller:ControllerRelation::Opponent,..Default::default()
        }}],vec![Operation::FightWithEnchantedCreature { target:Some(0) }]));
        let (catalog,mut state,aura,host)=setup_with_aura(aura_definition);
        let foe=state.create_copy_of_object(&catalog,SeatId(1),SeatId(1),host,Zone::Battlefield,false,None).unwrap();
        let entry_facts=layers::current_characteristics(&state,&catalog,aura).unwrap();
        let cause=events::emit(&mut state,EventKind::ZoneChanged {
            origin:Zone::Hand,from:None,destination:Zone::Battlefield,to:Some(aura),
            entry:entry_facts,details:None,
        }).unwrap();
        let mut entry=make_entry(aura,Some(ability.as_str()),vec![Target::Object { object:foe }],None);
        entry.object.kind=StackKind::TriggeredAbility;
        entry.trigger_context=TriggerContext::Entry { permanent:aura };
        entry.trigger_occurrence=Some(TriggerReceiptId { id:TriggerId(1),cause,discovery:Some(EventId(cause.0+1)) });
        let hits=|state:&State| prepare_enchanted_fight(state,&catalog,&entry,Some(0)).unwrap();
        assert_eq!(hits(&state).len(),2);
        let departure=events::ZoneProposal::for_object(&state,aura,Zone::Graveyard,None).unwrap();
        events::move_zone(&mut state,&catalog,departure).unwrap();
        let rows=hits(&state);
        assert_eq!(rows.len(),2);
        assert!(rows.iter().any(|row|row.source.object==Some(host) && row.target==events::DamageTarget::Object(foe)));
        let leave=events::ZoneProposal::for_object(&state,host,Zone::Hand,None).unwrap();
        let moved=events::move_zone(&mut state,&catalog,leave).unwrap();
        let enter=events::ZoneProposal::for_object(&state,moved.object,Zone::Battlefield,Some(ACTOR)).unwrap();
        events::move_zone(&mut state,&catalog,enter).unwrap();
        assert!(hits(&state).is_empty());
    }

    #[test]
    fn aura_move_retains_the_departed_link_but_not_a_reentered_host() {
        let (catalog, mut state, aura, host) = setup();
        let entry = make_entry(aura, None, vec![], None);
        assert_eq!(enchanted_creature_for_move(&state, &catalog, &entry).unwrap(), Some(host));
        let remove = events::ZoneProposal::for_object(&state, aura, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, remove).unwrap();
        assert_eq!(enchanted_creature_for_move(&state, &catalog, &entry).unwrap(), Some(host));
        let bounce = events::ZoneProposal::for_object(&state, host, Zone::Hand, None).unwrap();
        let moved = events::move_zone(&mut state, &catalog, bounce).unwrap();
        let reenter = events::ZoneProposal::for_object(&state, moved.object, Zone::Battlefield, Some(ACTOR)).unwrap();
        events::move_zone(&mut state, &catalog, reenter).unwrap();
        assert_eq!(enchanted_creature_for_move(&state, &catalog, &entry).unwrap(), None);
    }

    #[test]
    fn attached_dynamic_counters_double_live_amount_and_reject_unproved_x() {
        use crate::game::artifacts::Operation;
        let (catalog,mut state,aura,host) = setup();
        let entry = make_entry(aura,None,vec![],None);
        let double = Operation::DoubleEnchantedPlusCounters;
        assert!(!apply_bound_counter_rule(&mut state,&catalog,&entry,&double).unwrap());
        state.add_counters(host,"+1/+1",3).unwrap();
        assert!(apply_bound_counter_rule(&mut state,&catalog,&entry,&double).unwrap());
        assert_eq!(state.counter_count(host,"+1/+1").unwrap(),6);
        assert!(apply_bound_counter_rule(&mut state,&catalog,&entry,&Operation::CounterEnchantedPermanentByEntryX).is_err());
        assert_eq!(state.counter_count(host,"+1/+1").unwrap(),6);
        state.move_object(host,Zone::Graveyard,None).unwrap();
        assert!(!apply_bound_counter_rule(&mut state,&catalog,&entry,&double).unwrap());
    }

    #[test]
    fn attached_ops_apply_tap_counters_eot_modify_untap_and_regenerate() {
        let (catalog, mut state, aura, host) = setup();
        let entry = make_entry(aura, None, vec![], None);

        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Green),
            )
            .unwrap(),
            Some(host)
        );

        assert!(
            tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );
        assert!(state.object(host).unwrap().tapped);
        assert!(
            !tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );

        let receipts = add_counters_attached(
            &mut state,
            &catalog,
            &entry,
            aura,
            &[CardType::Creature],
            Some(ManaColor::Green),
            CounterKind::PlusOnePlusOne,
            2,
        )
        .unwrap();
        assert_eq!(receipts.len(), 1);
        assert_eq!(state.object(host).unwrap().counters.get("+1/+1"), Some(&2));
        assert!(
            add_counters_attached(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                None,
                CounterKind::PlusOnePlusOne,
                0,
            )
            .unwrap()
            .is_empty()
        );

        let modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 3,
            toughness: 1,
            keywords: vec![Keyword::Flying],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        assert!(
            modify_attached_eot(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Green),
                &modifier,
            )
            .unwrap()
        );
        let facts = layers::current_characteristics(&state, &catalog, host)
            .unwrap()
            .unwrap();
        assert_eq!(facts.power, Some(7));
        assert_eq!(facts.toughness, Some(5));
        assert!(facts.has_keyword(Keyword::Flying));

        assert!(
            untap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                .unwrap()
        );
        assert!(!state.object(host).unwrap().tapped);

        let targets = vec![Target::Object { object: host }];
        let activation = events::emit(
            &mut state,
            EventKind::AbilityActivated {
                equipment_attachment: None,
                permanent_types: Vec::new(), payer_cost: None,
                waterbend: None,
                loyalty_x: None,
                channel_x: None,
                seat: ACTOR,
                source: aura,
                ability: REGEN_ABILITY_ID.into(),
                targets: targets.clone(),
                spent: [0; 6],
                spent_sources: Vec::new(),
            },
        )
        .unwrap();
        let regen_entry = make_entry(aura, Some(REGEN_ABILITY_ID), targets, Some(activation));
        state.scheduler.stack.push(regen_entry.clone());
        assert!(
            regenerate_attached(
                &mut state,
                &catalog,
                &regen_entry,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Green),
            )
            .unwrap()
        );
        assert!(events::events_after(&state, EventId(0)).iter().any(|event| {
            matches!(
                event.kind,
                EventKind::RegenerationShieldCreated {
                    subject,
                    creator,
                    stack,
                    slot: 0,
                    ..
                } if subject == host && creator == ACTOR && stack == StackId(1)
            )
        }));
    }

    #[test]
    fn entry_x_reads_the_cast_of_the_preceding_stack_incarnation() {
        use crate::game::events::{TriggerContext,TriggerReceiptId,TriggerId};
        let (catalog,mut state,aura,host) = setup();
        let mut entry = make_entry(aura,None,vec![],None);
        entry.object.kind = StackKind::TriggeredAbility;
        let spell = ObjectRef { id:aura.id, incarnation:0 };
        let cast = events::emit(&mut state,EventKind::SpellCast {
            seat:ACTOR,source:spell,origin:Zone::Hand,ability:format!("{AURA_ID}:spell"),
            targets:vec![],spent:[0;6],spent_sources:vec![],kicker_paid:false,warped:false,evoked:false, offering:None,
            announced_x:Some(3),addons:vec![],default_destination:None,facts:None,
        }).unwrap();
        let arrival = events::emit_caused(&mut state,cast,EventKind::ZoneChanged {
            from:Some(spell),origin:Zone::Stack,to:Some(aura),destination:Zone::Battlefield,
            entry:None,details:None,
        }).unwrap();
        entry.trigger_occurrence = Some(TriggerReceiptId {id:TriggerId(1),cause:arrival,discovery:None});
        entry.trigger_context = TriggerContext::Entry { permanent:aura };
        assert!(apply_bound_counter_rule(&mut state,&catalog,&entry,&Operation::CounterEnchantedPermanentByEntryX).unwrap());
        assert_eq!(state.counter_count(host,"+1/+1").unwrap(),3);
        entry.trigger_context = TriggerContext::Entry { permanent:host };
        assert!(apply_bound_counter_rule(&mut state,&catalog,&entry,&Operation::CounterEnchantedPermanentByEntryX).is_err());
    }

    #[test]
    fn paid_aura_return_uses_exact_departure_and_host_incarnation() {
        use crate::game::artifacts::cost::{CostDeclaration, CostSlotId, PaidCostReceipt, PaidObjectCost};
        let (catalog, mut state, aura, host) = setup();
        let mut entry = make_entry(aura, Some(REGEN_ABILITY_ID), vec![], None);
        let proposal = events::ZoneProposal::for_object(&state, aura, Zone::Hand, None).unwrap();
        let arrival = events::move_zone_for_cost(
            &mut state, &catalog, proposal, events::DepartureCause::PaidCost {
                payer: ACTOR, ability: REGEN_ABILITY_ID.into(), cost_slot: CostSlotId::SOURCE,
                operation: events::PaidDepartureKind::ReturnToOwnerHand,
            }, events::DepartureDemand { attachments: true, ..Default::default() },
        ).unwrap();
        let apply = |state: &mut State, entry: &StackEntry| {
            add_counters_after_source_return(state, &catalog, entry, CounterKind::PlusOnePlusOne, 2)
        };
        assert!(apply(&mut state, &entry).is_err());
        let receipt = PaidCostReceipt {
            payer: ACTOR, announced_source: aura, ability: REGEN_ABILITY_ID.into(),
            declaration: CostDeclaration::default(), mana_spent: [0; 6], spent_sources: vec![],
            default_destination: None, intrinsic_counter_prohibition: false, objects: vec![],
            source_damage: None, counter: None, activation_price: None, granted_play: None,
            source_payment: Some(PaidObjectCost {
                slot: CostSlotId::SOURCE, occurrence: 0, object: aura,
                departure_event: arrival.event, tap_paid: false,
            }),
        };
        entry.paid_cost = Some(serde_json::from_value(serde_json::to_value(receipt).unwrap()).unwrap());
        assert!(apply(&mut state, &entry).unwrap());
        assert_eq!(state.object(host).unwrap().counters.get("+1/+1"), Some(&2));
        state.object_mut(host).unwrap().phased_out = true;
        assert!(!apply(&mut state, &entry).unwrap());
        state.object_mut(host).unwrap().phased_out = false;
        let gone = state.move_object(host, Zone::Hand, None).unwrap();
        let returned = state.move_object(gone, Zone::Battlefield, Some(ACTOR)).unwrap();
        assert!(!apply(&mut state, &entry).unwrap());
        assert!(state.object(returned).unwrap().counters.is_empty());
    }

    #[test]
    fn attached_death_counters_read_current_subtype_and_lock_departure_host() {
        let (catalog, mut state, source, host) = setup();
        let entry = make_entry(source,None,vec![],None);
        let rule = Operation::CounterEquippedCreatureBySubtype;
        assert!(apply_bound_counter_rule(&mut state,&catalog,&entry,&rule).unwrap());
        assert_eq!(state.counter_count(host,"+1/+1").unwrap(),1);
        layers::add_subtypes_and_modifier_until_end_of_turn(
            &mut state,&catalog,host,vec!["vampire".into()],None,
        ).unwrap();
        let movement = events::ZoneProposal::for_object(&state,source,Zone::Hand,None).unwrap();
        events::move_zone_for_cost(&mut state,&catalog,movement,events::DepartureCause::PaidCost {
            payer:ACTOR, ability:REGEN_ABILITY_ID.into(),
            cost_slot:crate::game::artifacts::cost::CostSlotId::SOURCE,
            operation:events::PaidDepartureKind::ReturnToOwnerHand,
        },events::DepartureDemand { attachments:true,..Default::default() }).unwrap();
        assert!(apply_bound_counter_rule(&mut state,&catalog,&entry,&rule).unwrap());
        assert_eq!(state.counter_count(host,"+1/+1").unwrap(),3);
        let departed = state.move_object(host,Zone::Hand,None).unwrap();
        state.move_object(departed,Zone::Battlefield,Some(ACTOR)).unwrap();
        assert!(!apply_bound_counter_rule(&mut state,&catalog,&entry,&rule).unwrap());
    }

    #[test]
    fn source_aura_attachment_keeps_only_the_original_departure_link() {
        let (catalog, mut state, aura, host) = setup();
        assert_eq!(source_aura_attachment(&state, &catalog, aura).unwrap(), Some(host));
        let movement = events::ZoneProposal::for_object(&state, aura, Zone::Hand, None).unwrap();
        events::move_zone_for_cost(&mut state, &catalog, movement, events::DepartureCause::PaidCost {
            payer: ACTOR, ability: REGEN_ABILITY_ID.into(),
            cost_slot: crate::game::artifacts::cost::CostSlotId::SOURCE,
            operation: events::PaidDepartureKind::ReturnToOwnerHand,
        }, events::DepartureDemand { attachments: true, ..Default::default() }).unwrap();
        assert_eq!(source_aura_attachment(&state, &catalog, aura).unwrap(), Some(host));

        let hand_ref = state.move_object(host, Zone::Hand, None).unwrap();
        state.move_object(hand_ref, Zone::Battlefield, Some(ACTOR)).unwrap();
        assert_eq!(source_aura_attachment(&state, &catalog, aura).unwrap(), None);
    }

    #[test]
    fn detached_and_off_battlefield_source_fizzle_cleanly() {
        let (catalog, mut state, aura, host) = setup();
        let entry = make_entry(aura, None, vec![], None);
        let modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };

        state.detach(aura).unwrap();
        assert_eq!(
            resolve_attached_permanent(&state, &catalog, aura, &[CardType::Creature], None)
                .unwrap(),
            None
        );
        assert!(
            !tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );
        assert!(
            !untap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                .unwrap()
        );
        assert!(
            add_counters_attached(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                None,
                CounterKind::PlusOnePlusOne,
                1,
            )
            .unwrap()
            .is_empty()
        );
        assert!(
            !modify_attached_eot(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                None,
                &modifier,
            )
            .unwrap()
        );
        assert!(
            !regenerate_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                .unwrap()
        );
        assert!(!state.object(host).unwrap().tapped);

        // Source leaving battlefield also fizzles even if attached_to were stale.
        state.attach_to_object(aura, host).unwrap();
        state.object_mut(aura).unwrap().zone = Zone::Graveyard;
        assert_eq!(
            resolve_attached_permanent(&state, &catalog, aura, &[], None).unwrap(),
            None
        );
    }

    #[test]
    fn colored_attached_counter_commits_only_for_current_matching_host() {
        let (catalog, mut state, source, host) = setup();
        let entry = make_entry(source, None, vec![], None);
        let place = |state: &mut State, color| {
            add_counters_attached(state, &catalog, &entry, source, &[CardType::Creature],
                Some(color), CounterKind::PlusOnePlusOne, 1).unwrap()
        };
        assert!(place(&mut state, ManaColor::Red).is_empty());
        let receipts = place(&mut state, ManaColor::Green);
        assert_eq!(receipts.len(), 1);
        assert_eq!(state.object(host).unwrap().counters.get("+1/+1"), Some(&1));
        state.move_object(host, Zone::Graveyard, None).unwrap();
        assert!(place(&mut state, ManaColor::Green).is_empty());
    }

    #[test]
    fn host_type_and_color_mismatch_fizzle_and_untargeted_regen_fails_closed() {
        let (catalog, mut state, aura, host) = setup();
        let entry = make_entry(aura, None, vec![], None);

        // Color mismatch fizzles against a green host.
        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Red),
            )
            .unwrap(),
            None
        );
        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Colorless),
            )
            .unwrap(),
            None
        );

        // Untargeted attached regeneration fails closed instead of forging a shield.
        let err = regenerate_attached(
            &mut state,
            &catalog,
            &entry,
            aura,
            &[CardType::Creature],
            Some(ManaColor::Green),
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        // Host changes from green creature to colorless land.
        state.object_mut(host).unwrap().definition = LAND_ID.into();
        assert_eq!(
            resolve_attached_permanent(&state, &catalog, aura, &[CardType::Creature], None)
                .unwrap(),
            None
        );
        assert!(
            !tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );
        assert!(
            !modify_attached_eot(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[],
                None,
                &Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: vec![],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )
            .unwrap()
        );
        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Land],
                Some(ManaColor::Colorless),
            )
            .unwrap(),
            Some(host)
        );
        assert!(
            !events::events_after(&state, EventId(0))
                .iter()
                .any(|event| matches!(event.kind, EventKind::TapChanged { .. }))
        );
    }

    #[test]
    fn replay_and_snapshot_hash_are_deterministic() {
        let run = || {
            let (catalog, mut state, aura, _host) = setup();
            let entry = make_entry(aura, None, vec![], None);
            assert!(
                tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                    .unwrap()
            );
            assert_eq!(
                add_counters_attached(
                    &mut state,
                    &catalog,
                    &entry,
                    aura,
                    &[CardType::Creature],
                    Some(ManaColor::Green),
                    CounterKind::PlusOnePlusOne,
                    1,
                )
                .unwrap()
                .len(),
                1
            );
            assert!(
                modify_attached_eot(
                    &mut state,
                    &catalog,
                    &entry,
                    aura,
                    &[CardType::Creature],
                    None,
                    &Modifier {
                        granted_abilities: Vec::new(),
                        power: 2,
                        toughness: 0,
                        keywords: vec![Keyword::Flying],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                )
                .unwrap()
            );
            assert!(
                untap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                    .unwrap()
            );
            let hash = snapshot_sha256(&state, &catalog);
            let snap = state.snapshot(catalog.fingerprint());
            (snap, hash)
        };

        let (snap_a, hash_a) = run();
        let (snap_b, hash_b) = run();
        assert_eq!(snap_a, snap_b);
        assert_eq!(hash_a, hash_b);
        let _ = OPPONENT;
    }
}


/// The exact untargeted attachment death may return its own Aura alone or
/// after returning the creature which carried it.
pub(in crate::game::effects) fn admits_transformed_aura_return(
    catalog: &Catalog,
    ability: &crate::game::artifacts::AbilityDefinition,
) -> bool {
    use crate::game::artifacts::{
        AbilityKind, CardLayout, CardType, Operation, TriggerEvent,
        instruction::{AttachmentReturnGraveyardScope, AttachmentReturnTiming},
    };
    use crate::game::events::{
        SourceRoster, death_observers::{DiesObserverFilter, DiesSubjectFilter},
    };
    catalog.schema_version() == 6 && !ability.has_mode_shape()
        && ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered { source: SourceRoster::Battlefield, filter, intervening: None },
        } if *filter == DiesObserverFilter { subject: DiesSubjectFilter::AttachedToSource, ..Default::default() })
        && catalog.card_for_ability(&ability.id).is_some_and(|definition| {
            use crate::game::artifacts::instruction::ReanimateReturnController;
            let Some(back) = definition.secondary_face.as_ref() else { return false; };
            let exact_aura_return = Operation::ReanimateAttachmentDeparture {
                graveyard_scope: AttachmentReturnGraveyardScope::Any,
                timing: AttachmentReturnTiming::Immediate, transformed: true,
            };
            definition.layout == CardLayout::Transform && definition.aura_enchant.is_some()
                && definition.abilities.iter().any(|front| front == ability)
                && back.aura_enchant.is_none()
                && (back.card_types == [CardType::Creature]
                    && ability.instructions == [exact_aura_return.clone()]
                    || back.card_types == [CardType::Land] && matches!(ability.instructions.as_slice(), [
                        Operation::ReanimateContextCardLki {
                            controller: ReanimateReturnController::Controller, tapped: false,
                            entry_counter: None, return_as_enchantment: false, transformed_entry: false,
                        },
                        aura_return,
                    ] if *aura_return == exact_aura_return))
        })
}

pub(super) fn transformed_aura_return_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<events::ZoneProposal>, Error> {
    let invalid = || super::invalid_state("Transformed Aura return lost its attachment death receipt");
    let ability = super::resolution_ability(catalog, entry)?.ok_or_else(invalid)?;
    if !admits_transformed_aura_return(catalog, ability) {
        return Err(invalid());
    }
    let source = entry.object.source.ok_or_else(invalid)?;
    let cause = crate::game::scheduler::original_source_transform_cause(state, entry)?;
    let Some(events::EventKind::ZoneChanged {
        from: Some(host), origin: Zone::Battlefield, destination: Zone::Graveyard, ..
    }) = events::event_at(state, cause).map(|row| &row.kind) else {
        return Err(invalid());
    };
    if !events::departure(state, *host).is_some_and(|departure| {
        departure.event == cause && departure.had_attachment(source)
    }) {
        return Err(invalid());
    }
    let Some(departure) = events::departure(state, source) else { return Ok(Vec::new()); };
    if !departure.before.is_physical_card()
        || !super::death_returns::is_bound_aura_death(state, departure, *host, cause)
        || !departure.left_battlefield_to_graveyard() || departure.before.definition != entry.object.program.card
        || !state.can_return_departed_permanent(catalog, departure.arrival, Zone::Graveyard)
        || !state.player(entry.object.controller).is_ok_and(|player| player.in_game)
    {
        return Ok(Vec::new());
    }
    Ok(vec![events::ZoneProposal::for_object(
        state, departure.arrival, Zone::Battlefield, Some(entry.object.controller),
    )?])
}
