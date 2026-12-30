//! Immutable entry-time facts for the existing zone transaction.

use super::EventError;
use super::zone::{
    ZoneChoiceKind, ZoneDeparture, ZoneProposal, ZoneSelection, madness_discard_redirect,
};
use super::{EventKind, event_at};
use crate::game::artifacts::cost::{KickerEntryCounterSpec, PaidCostReceipt};
use crate::game::artifacts::entry::{
    BasicLandType, CounterReplacementCondition, EntryCounterEffectScope, EntryCounterRelation,
    EntryCounterTargetKind, EntryRule, LandCountMetric, compute_dynamic_entry_amount,
    kicker_entry_keyword_counter,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, ObjectRead};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, CounterKind,
    ManaColor,
};
use crate::game::layers::{
    CharacteristicFacts, MatchContext, ReadStage, current_characteristics, read_quantity_wide,
    select_battlefield,
};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{Card, ObjectRef, SeatId, SiegeMode, State, Zone};
use serde::{Deserialize, Serialize};

pub(super) const ENTRY_COLORS: [ManaColor; 5] = [
    ManaColor::White,
    ManaColor::Blue,
    ManaColor::Black,
    ManaColor::Red,
    ManaColor::Green,
];

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct LifeOption {
    ability: AbilityId,
    amount: u32,
    before: i32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct CreatureTypeOption {
    ability: AbilityId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    options: Vec<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct SeatOption {
    ability: AbilityId,
    candidates: Vec<SeatId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct RevealHandOption {
    ability: AbilityId,
    candidates: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EntryPlan {
    pub subject: ObjectRef,
    pub controller: SeatId,
    tapped: bool,
    counters: Option<EntryCounters>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    keyword_counter: Option<EntryCounters>,
    life: Option<LifeOption>,
    color: Option<AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    creature_type: Option<CreatureTypeOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    player: Option<SeatOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    opponent: Option<SeatOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    siege_mode: Option<AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    reveal_hand: Option<RevealHandOption>,
    // Even with an automatic answer, the live check-land outcome is part
    // of the immutable draft and must still match at completion.
    pub extended: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EntryCounters {
    pub kind: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(super) struct EntryResult {
    pub tapped: bool,
    pub counters: Option<EntryCounters>,
    #[allow(dead_code)]
    pub keyword_counter: Option<EntryCounters>,
    pub color: Option<ManaColor>,
    pub creature_type: Option<String>,
    pub player: Option<SeatId>,
    pub opponent: Option<SeatId>,
    pub siege_mode: Option<SiegeMode>,
    pub revealed_card: Option<ObjectRef>,
    pub life_paid: u32,
}

fn destination_controller(proposal: &ZoneProposal, before: &ZoneDeparture) -> SeatId {
    proposal
        .controller
        .unwrap_or(if before.origin == Zone::Stack {
            before.controller
        } else {
            before.owner
        })
}

/// Validate Wave R22's `discard_actor` origin fact across a hand `ZoneProposal`
/// and `ZoneDeparture`. Returns `Ok(None)` for non-hand entries, fails closed
/// with `Unsupported` when `discard_actor` is absent, and rejects mismatched
/// proposal/departure actors or owners.
fn validate_discard_origin(
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    missing_message: &'static str,
) -> Result<Option<SeatId>, EventError> {
    if before.origin != Zone::Hand {
        return Ok(None);
    }
    if proposal.owner != before.owner {
        return Err(EventError::Invalid(
            "discard-origin receipt owner does not match the departing card",
        ));
    }
    if let (Some(proposal_actor), Some(departure_actor)) =
        (proposal.discard_actor, before.discard_actor)
        && proposal_actor != departure_actor
    {
        return Err(EventError::Invalid(
            "discard-origin receipt disagrees between proposal and departure",
        ));
    }
    let actor = before
        .discard_actor
        .or(proposal.discard_actor)
        .ok_or(EventError::Unsupported(missing_message))?;
    Ok(Some(actor))
}

fn resolve_opponent_discard_entry(
    state: &State,
    plan: &mut EntryPlan,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    entry_counters: u32,
) -> Result<(), EventError> {
    let Some(actor) = validate_discard_origin(
        proposal,
        before,
        "opponent-discard battlefield entry requires discard_actor origin receipt",
    )?
    else {
        return Ok(());
    };
    if !state.player(actor)?.in_game || !state.player(before.owner)?.in_game {
        return Err(EventError::Invalid(
            "discard-origin receipt names an inactive participant",
        ));
    }
    if actor == before.owner {
        return Err(EventError::Invalid(
            "opponent-discard battlefield entry requires a discard caused by an opponent",
        ));
    }
    if entry_counters > 0 {
        push_planned_counter(
            plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: entry_counters,
            },
        )?;
    }
    Ok(())
}

pub(super) fn merge_entry_counters(
    placed: &mut Vec<EntryCounters>,
    incoming: EntryCounters,
) -> Result<(), EventError> {
    if incoming.amount == 0 {
        return Ok(());
    }
    if let Some(existing) = placed
        .iter_mut()
        .find(|existing| existing.kind == incoming.kind)
    {
        existing.amount = existing
            .amount
            .checked_add(incoming.amount)
            .ok_or(EventError::Invalid("entry counter result overflow"))?;
    } else {
        placed.push(incoming);
    }
    Ok(())
}

fn merge_counter_slot(
    slot: &mut Option<EntryCounters>,
    entry: EntryCounters,
    overflow_message: &'static str,
) -> Result<bool, EventError> {
    match slot {
        None => {
            *slot = Some(entry);
            Ok(true)
        }
        Some(existing) if existing.kind == entry.kind => {
            existing.amount = existing
                .amount
                .checked_add(entry.amount)
                .ok_or(EventError::Invalid(overflow_message))?;
            Ok(true)
        }
        Some(_) => Ok(false),
    }
}

fn push_planned_counter(plan: &mut EntryPlan, entry: EntryCounters) -> Result<(), EventError> {
    if entry.amount == 0 {
        return Ok(());
    }
    if merge_counter_slot(
        &mut plan.counters,
        entry,
        "entry counter total overflow",
    )? {
        return Ok(());
    }
    if merge_counter_slot(
        &mut plan.keyword_counter,
        entry,
        "secondary entry counter total overflow",
    )? {
        return Ok(());
    }
    Err(EventError::Unsupported(
        "more than two distinct entry counter kinds require multi-counter zone commit support",
    ))
}

pub(super) fn prepare_entry_plan(
    state: &State,
    catalog: &Catalog,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<Option<EntryPlan>, EventError> {
    if proposal.destination != Zone::Battlefield || before.origin == Zone::Battlefield {
        return Ok(None);
    }
    let definition = catalog
        .card(&before.definition)
        .ok_or(EventError::Invalid("entry source has no loaded definition"))?;
    let controller = destination_controller(proposal, before);
    let mut plan = EntryPlan {
        subject: proposal.object,
        controller,
        tapped: false,
        counters: None,
        keyword_counter: None,
        life: None,
        color: None,
        creature_type: None,
        player: None,
        opponent: None,
        siege_mode: None,
        reveal_hand: None,
        extended: false,
    };
    let mut has_tap_rule = false;
    let mut has_counter_rule = false;
    let mut has_intrinsic_rule = false;
    let mut has_copy_rule = false;
    let mut has_creature_type_rule = false;
    let mut has_player_rule = false;
    let mut has_opponent_rule = false;
    let mut has_siege_mode_rule = false;
    for ability in &definition.abilities {
        let AbilityKind::Entry { rule } = &ability.kind else {
            continue;
        };
        rule.validate_for_definition(definition)
            .map_err(EventError::Dependency)?;
        if rule.is_tap_replacement() {
            if has_tap_rule {
                return Err(EventError::Unsupported("competing entry tap replacements"));
            }
            has_tap_rule = true;
        }
        if matches!(
            rule,
            EntryRule::PlusOneCounters { .. }
                | EntryRule::Counters { .. }
                | EntryRule::DynamicCounters { .. }
                | EntryRule::IfKickedCounters { .. }
        ) {
            if has_counter_rule {
                return Err(EventError::Unsupported(
                    "competing entry counter replacements",
                ));
            }
            has_counter_rule = true;
        }
        match rule {
            EntryRule::Tapped => plan.tapped = true,
            EntryRule::PlusOneCounters { amount } => {
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        amount: *amount,
                    },
                )?;
            }
            EntryRule::Counters { counter, amount } => {
                plan.extended = true;
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: *counter,
                        amount: *amount,
                    },
                )?;
            }
            EntryRule::IntrinsicCounter {
                counter,
                amount,
                required_type,
            } => {
                if has_intrinsic_rule {
                    return Err(EventError::Unsupported(
                        "competing intrinsic entry counter rules",
                    ));
                }
                has_intrinsic_rule = true;
                if required_type.is_some_and(|req| !req.matches_definition(definition)) {
                    return Err(EventError::Invalid(
                        "intrinsic entry counter does not match the entering card type",
                    ));
                }
                plan.extended = true;
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: *counter,
                        amount: *amount,
                    },
                )?;
            }
            EntryRule::DynamicCounters {
                counter,
                amount,
                coefficient,
                offset,
            } => {
                plan.extended = true;
                let resolved = resolve_dynamic_entry_counters(
                    state,
                    catalog,
                    definition,
                    proposal,
                    before,
                    controller,
                    amount,
                    *coefficient,
                    *offset,
                )?;
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: *counter,
                        amount: resolved,
                    },
                )?;
            }
            EntryRule::IfKickedCounters { spec } => {
                plan.extended = true;
                let amount =
                    resolve_kicked_entry_counters(state, definition, proposal, before, *spec)?;
                if amount > 0 {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            amount,
                        },
                    )?;
                    if let Some(keyword) = spec.keyword {
                        push_planned_counter(
                            &mut plan,
                            EntryCounters {
                                kind: kicker_entry_keyword_counter(keyword),
                                amount: 1,
                            },
                        )?;
                    }
                }
            }
            EntryRule::OpponentDiscardToBattlefield { entry_counters } => {
                plan.extended = true;
                resolve_opponent_discard_entry(
                    state,
                    &mut plan,
                    proposal,
                    before,
                    *entry_counters,
                )?;
            }
            EntryRule::MadnessDiscard { .. } => {
                let _ = madness_discard_redirect(definition)?;
                let _ = validate_discard_origin(
                    proposal,
                    before,
                    "madness discard replacement requires discard_actor origin receipt",
                )?;
                return Err(EventError::Unsupported(
                    "madness discard replacement applies to hand-to-graveyard discards, not direct battlefield entry",
                ));
            }
            EntryRule::TappedUnlessLifePaid { amount } => {
                if !definition.card_types.contains(&CardType::Land) {
                    return Err(EventError::Unsupported(
                        "entry life rule requires its authored land",
                    ));
                }
                plan.extended = true;
                plan.life = Some(LifeOption {
                    ability: ability.id.clone(),
                    amount: *amount,
                    before: state.player(controller)?.life,
                });
            }
            EntryRule::TappedUnlessControlledBasicType { basic_land_types } => {
                if !definition.card_types.contains(&CardType::Land) {
                    return Err(EventError::Unsupported(
                        "entry subtype rule requires its authored land",
                    ));
                }
                plan.extended = true;
                plan.tapped = !controls_matching_land(
                    state,
                    catalog,
                    controller,
                    proposal.object,
                    basic_land_types,
                )?;
            }
            EntryRule::ChooseColor if plan.color.is_none() => {
                plan.extended = true;
                plan.color = Some(ability.id.clone());
            }
            EntryRule::ChooseColor => {
                return Err(EventError::Unsupported(
                    "competing entry designation rules",
                ));
            }
            EntryRule::ChooseSiegeMode => {
                if has_siege_mode_rule {
                    return Err(EventError::Unsupported(
                        "competing siege mode entry choices",
                    ));
                }
                has_siege_mode_rule = true;
                if !definition.has_type(CardType::Battle)
                    || !definition
                        .subtypes
                        .iter()
                        .any(|subtype| subtype.eq_ignore_ascii_case("siege"))
                {
                    return Err(EventError::Invalid(
                        "siege entry mode choice requires a Battle Siege card definition",
                    ));
                }
                plan.extended = true;
                plan.siege_mode = Some(ability.id.clone());
            }
            EntryRule::TappedUnlessControlledBasicTypes {
                basic_land_types,
                minimum_opponents,
            } => {
                plan.extended = true;
                if !basic_land_types.is_empty() {
                    plan.tapped = !controls_matching_land(
                        state,
                        catalog,
                        controller,
                        proposal.object,
                        basic_land_types,
                    )?;
                } else if let Some(minimum) = minimum_opponents {
                    let opponents = state
                        .players()
                        .iter()
                        .filter(|player| player.in_game && player.id != controller)
                        .count();
                    plan.tapped = u64::try_from(opponents)
                        .map_err(|_| EventError::Invalid("opponent count overflow"))?
                        < u64::from(*minimum);
                } else {
                    return Err(EventError::Invalid(
                        "multi-type or opponent-count entry rule requires exactly one condition",
                    ));
                }
            }
            EntryRule::TappedUnlessRevealFromHand {
                subtypes_any,
                unless_controls_subtype,
            } => {
                plan.extended = true;
                if *unless_controls_subtype
                    && controls_any_subtype(
                        state,
                        catalog,
                        controller,
                        proposal.object,
                        subtypes_any,
                    )?
                {
                    plan.tapped = false;
                } else {
                    let candidates = revealable_hand_cards(
                        state,
                        catalog,
                        controller,
                        proposal.object,
                        subtypes_any,
                    )?;
                    if candidates.is_empty() {
                        plan.tapped = true;
                    } else {
                        plan.reveal_hand = Some(RevealHandOption {
                            ability: ability.id.clone(),
                            candidates,
                        });
                    }
                }
            }
            EntryRule::TappedUnlessControlledLandCount {
                metric,
                minimum,
                maximum,
                tapped_when_met,
            } => {
                plan.extended = true;
                let value = evaluate_land_count_metric(
                    state,
                    catalog,
                    controller,
                    proposal.object,
                    *metric,
                )?;
                let met = minimum.is_none_or(|min| value >= i64::from(min))
                    && maximum.is_none_or(|max| value <= i64::from(max));
                plan.tapped = if *tapped_when_met { met } else { !met };
            }
            EntryRule::EntersAsCopy { selection, .. } => {
                if has_copy_rule {
                    return Err(EventError::Unsupported(
                        "competing enters-as-copy replacements",
                    ));
                }
                has_copy_rule = true;
                if selection.zones.as_slice() != [Zone::Battlefield] {
                    return Err(EventError::Unsupported(
                        "enters-as-copy currently requires a battlefield selection domain",
                    ));
                }
                let candidates: Vec<ObjectRef> = select_battlefield(
                    state,
                    catalog,
                    selection,
                    MatchContext {
                        controller,
                        source: Some(proposal.object),
                    },
                )
                .map_err(EventError::Dependency)?
                .into_iter()
                .filter(|&candidate| candidate != proposal.object)
                .collect();
                if !candidates.is_empty() {
                    return Err(EventError::Unsupported(
                        "enters-as-copy with eligible targets requires ZoneChoiceKind::EntryCopy, permanent copy-form installation, and CR 616 EntersCopy wiring in events/zone.rs",
                    ));
                }
            }
            EntryRule::ChooseCreatureType {
                options,
                counter_per_controlled,
            } => {
                if has_creature_type_rule {
                    return Err(EventError::Unsupported(
                        "competing creature-type entry choices",
                    ));
                }
                has_creature_type_rule = true;
                if definition.has_type(CardType::Instant) || definition.has_type(CardType::Sorcery)
                {
                    return Err(EventError::Invalid(
                        "creature-type entry choice requires a permanent card definition",
                    ));
                }
                if counter_per_controlled.is_some() {
                    return Err(EventError::Unsupported(
                        "choose-creature-type with counter_per_controlled requires post-choice counter scaling in events/zone.rs",
                    ));
                }
                plan.extended = true;
                plan.creature_type = Some(CreatureTypeOption {
                    ability: ability.id.clone(),
                    options: options.clone(),
                });
            }
            EntryRule::ChoosePlayer { count } => {
                if has_player_rule {
                    return Err(EventError::Unsupported(
                        "competing player entry choices",
                    ));
                }
                has_player_rule = true;
                let live_players: Vec<SeatId> = state
                    .players()
                    .iter()
                    .filter(|player| player.in_game)
                    .map(|player| player.id)
                    .collect();
                if live_players.len() < usize::from(*count) {
                    return Err(EventError::Invalid(
                        "not enough live players for entry player choice",
                    ));
                }
                if *count != 1 {
                    return Err(EventError::Unsupported(
                        "choose-player with count > 1 requires upgrading Card.chosen_player from Option<SeatId> to a bounded seat list",
                    ));
                }
                plan.extended = true;
                plan.player = Some(SeatOption {
                    ability: ability.id.clone(),
                    candidates: live_players,
                });
            }
            EntryRule::ChooseOpponent {
                changes_entry_controller,
                counter_per_controlled_creature,
            } => {
                if has_opponent_rule {
                    return Err(EventError::Unsupported(
                        "competing opponent entry choices",
                    ));
                }
                has_opponent_rule = true;
                let live_opponents: Vec<SeatId> = state
                    .players()
                    .iter()
                    .filter(|player| player.in_game && player.id != controller)
                    .map(|player| player.id)
                    .collect();
                if live_opponents.is_empty() {
                    return Err(EventError::Invalid(
                        "no live opponent available for entry opponent choice",
                    ));
                }
                if *changes_entry_controller {
                    return Err(EventError::Unsupported(
                        "choose-opponent with changes_entry_controller requires controller redirect wiring in ResolvedZoneMove",
                    ));
                }
                if counter_per_controlled_creature.is_some() {
                    return Err(EventError::Unsupported(
                        "choose-opponent with counter_per_controlled_creature requires post-choice counter scaling in events/zone.rs",
                    ));
                }
                plan.extended = true;
                plan.opponent = Some(SeatOption {
                    ability: ability.id.clone(),
                    candidates: live_opponents,
                });
            }
            EntryRule::ModifiesEntryCounters { .. } => {
                // Under CR 614.12, a permanent's own static counter-placement
                // replacement does not modify its own entry before it is on the
                // battlefield; active battlefield modifiers are evaluated below.
            }
        }
    }
    if plan.counters.is_some() || plan.keyword_counter.is_some() {
        apply_battlefield_entry_counter_modifiers(
            state,
            catalog,
            controller,
            proposal.object,
            definition,
            &mut plan,
        )?;
    }
    Ok(Some(plan))
}

/// Shared CR 614.12 stack-spell receipt verifier for both kicked and X-based
/// self-entry counter rules. Non-stack arrivals yield ``Ok(None)``. Stack
/// arrivals fail closed if the resolving spell, paid cost receipt, or
/// committed ``SpellCast`` announcement is missing, mismatched, or forged.
fn verified_stack_spell_receipt<'a>(
    state: &'a State,
    definition: &'a CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<Option<(&'a PaidCostReceipt, &'a AbilityDefinition, bool)>, EventError> {
    if before.origin != Zone::Stack {
        return Ok(None);
    }
    let entry = stack(state)
        .iter()
        .find(|candidate| {
            candidate.object.kind == StackKind::Spell
                && candidate.object.source == Some(before.object)
                && candidate.object.source == Some(proposal.object)
        })
        .ok_or(EventError::Invalid(
            "self-entry counter rule requires its resolving stack spell",
        ))?;
    let paid = entry.paid_cost.as_ref().ok_or(EventError::Invalid(
        "self-entry counter rule requires a paid cost receipt",
    ))?;
    if paid.payer != entry.object.controller
        || paid.announced_source.id != before.object.id
        || paid.announced_source.incarnation.checked_add(1) != Some(before.object.incarnation)
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
    {
        return Err(EventError::Invalid(
            "paid entry receipt does not bind the resolving stack spell",
        ));
    }
    let spell_ability = definition
        .abilities
        .iter()
        .find(|ability| {
            ability.id == paid.ability
                && matches!(
                    ability.kind,
                    AbilityKind::Spell | AbilityKind::OverloadedSpell { .. }
                )
        })
        .ok_or(EventError::Invalid(
            "paid entry receipt names an unknown spell ability",
        ))?;
    paid.validate_for(spell_ability.costs.as_ref())
        .map_err(EventError::Dependency)?;
    let cast_event = entry.action_announcement.ok_or(EventError::Invalid(
        "self-entry spell lacks its committed SpellCast announcement",
    ))?;
    let kicker_event = match event_at(state, cast_event).map(|row| &row.kind) {
        Some(EventKind::SpellCast {
            seat,
            source,
            ability,
            spent,
            kicker_paid,
            ..
        }) if *seat == paid.payer
            && *source == before.object
            && ability == &paid.ability
            && *spent == paid.mana_spent =>
        {
            *kicker_paid
        }
        _ => {
            return Err(EventError::Invalid(
                "paid entry receipt differs from its committed SpellCast event",
            ));
        }
    };
    Ok(Some((paid, spell_ability, kicker_event)))
}

fn resolve_kicked_entry_counters(
    state: &State,
    definition: &CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    spec: KickerEntryCounterSpec,
) -> Result<u32, EventError> {
    spec.validate().map_err(EventError::Dependency)?;
    let Some((paid, spell_ability, kicker_event)) =
        verified_stack_spell_receipt(state, definition, proposal, before)?
    else {
        return Ok(0);
    };
    let amount = spec
        .counters_for(paid, spell_ability.costs.as_ref())
        .map_err(EventError::Dependency)?;
    if amount == 0 {
        return Ok(0);
    }
    if !kicker_event {
        return Err(EventError::Invalid(
            "kicked entry receipt differs from its committed SpellCast event",
        ));
    }
    Ok(amount)
}

#[allow(clippy::too_many_arguments)]
fn resolve_dynamic_entry_counters(
    state: &State,
    catalog: &Catalog,
    definition: &CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    controller: SeatId,
    amount: &AmountExpr,
    coefficient: u32,
    offset: u32,
) -> Result<u32, EventError> {
    let raw = match amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
            match verified_stack_spell_receipt(state, definition, proposal, before)? {
                None => 0i64,
                Some((paid, _, _)) => {
                    let announced_x = paid.declaration.announced_x.ok_or(EventError::Invalid(
                        "dynamic X entry counter requires an announced X cost declaration",
                    ))?;
                    i64::from(announced_x)
                }
            }
        }
        AmountExpr::PublicQuery {
            quantity,
            read: ObjectRead::Current,
        } => {
            let value = read_quantity_wide(
                state,
                catalog,
                quantity,
                MatchContext {
                    controller,
                    source: Some(proposal.object),
                },
                ReadStage::StablePublic,
            )
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid(
                "dynamic entry counter public query is unavailable",
            ))?;
            value
        }
        _ => {
            return Err(EventError::Unsupported(
                "unsupported dynamic entry counter amount source",
            ));
        }
    };
    compute_dynamic_entry_amount(raw, coefficient, offset).map_err(EventError::Dependency)
}

fn has_subtype_label(subtypes: &[String], expected: &str) -> bool {
    subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case(expected))
}

fn card_type_matches_label(card_type: CardType, label: &str) -> bool {
    let expected = match card_type {
        CardType::Land => "land",
        CardType::Creature => "creature",
        CardType::Artifact => "artifact",
        CardType::Enchantment => "enchantment",
        CardType::Instant => "instant",
        CardType::Sorcery => "sorcery",
        CardType::Planeswalker => "planeswalker",
        CardType::Battle => "battle",
        CardType::Kindred => "kindred",
    };
    expected.eq_ignore_ascii_case(label)
}

fn definition_matches_type_label(definition: &CardDefinition, label: &str) -> bool {
    definition
        .card_types
        .iter()
        .any(|&card_type| card_type_matches_label(card_type, label))
        || has_subtype_label(&definition.subtypes, label)
}

fn controls_matching_land(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    types: &[BasicLandType],
) -> Result<bool, EventError> {
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry land check roster is stale"))?;
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        let Some(facts) =
            current_characteristics(state, catalog, reference).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller
            && facts.has_type(CardType::Land)
            && types
                .iter()
                .any(|kind| has_subtype_label(&facts.subtypes, kind.as_str()))
        {
            return Ok(true);
        }
    }
    Ok(false)
}

fn controls_any_subtype(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    subtypes_any: &[String],
) -> Result<bool, EventError> {
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry subtype check roster is stale"))?;
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        let Some(facts) =
            current_characteristics(state, catalog, reference).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller
            && subtypes_any
                .iter()
                .any(|expected| has_subtype_label(&facts.subtypes, expected))
        {
            return Ok(true);
        }
    }
    Ok(false)
}

fn revealable_hand_cards(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    subtypes_any: &[String],
) -> Result<Vec<ObjectRef>, EventError> {
    let mut candidates = Vec::new();
    for &id in state.objects_in(controller, Zone::Hand) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry hand reveal roster is stale"))?;
        if card.reference() == entering {
            continue;
        }
        let definition = catalog
            .card(&card.definition)
            .ok_or(EventError::Invalid("hand card has no loaded definition"))?;
        if subtypes_any
            .iter()
            .any(|expected| has_subtype_label(&definition.subtypes, expected))
        {
            candidates.push(card.reference());
        }
    }
    Ok(candidates)
}

fn count_controlled_battlefield(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    predicate: impl Fn(&Card, &CharacteristicFacts) -> bool,
) -> Result<i64, EventError> {
    let mut count = 0i64;
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry count check roster is stale"))?;
        let reference = card.reference();
        if reference == entering || card.phased_out {
            continue;
        }
        let Some(facts) =
            current_characteristics(state, catalog, reference).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller && predicate(card, &facts) {
            count = count
                .checked_add(1)
                .ok_or(EventError::Invalid("entry metric count overflow"))?;
        }
    }
    Ok(count)
}

fn card_is_printed_basic(state: &State, catalog: &Catalog, card: &Card) -> bool {
    let definition_id = state
        .copied_token_form(card.reference())
        .map_or(&card.definition, |form| &form.definition);
    catalog
        .card(definition_id)
        .is_some_and(|definition| definition.basic)
}

fn evaluate_land_count_metric(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    metric: LandCountMetric,
) -> Result<i64, EventError> {
    match metric {
        LandCountMetric::ControllerLands => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land)
            })
        }
        LandCountMetric::ControllerBasicLands => {
            count_controlled_battlefield(state, catalog, controller, entering, |card, facts| {
                facts.has_type(CardType::Land) && card_is_printed_basic(state, catalog, card)
            })
        }
        LandCountMetric::ControllerPlains => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "plains")
            })
        }
        LandCountMetric::ControllerIslands => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "island")
            })
        }
        LandCountMetric::ControllerSwamps => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "swamp")
            })
        }
        LandCountMetric::ControllerMountains => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "mountain")
            })
        }
        LandCountMetric::ControllerForests => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "forest")
            })
        }
        LandCountMetric::ControllerLegendaryCreatures => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.legendary && facts.has_type(CardType::Creature)
            })
        }
        LandCountMetric::ControllerLegendaryGreenCreatures => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.legendary
                    && facts.has_type(CardType::Creature)
                    && facts.colors.contains(&ManaColor::Green)
            })
        }
        LandCountMetric::ControllerMountsOrVehicles => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                has_subtype_label(&facts.subtypes, "mount")
                    || has_subtype_label(&facts.subtypes, "vehicle")
            })
        }
        LandCountMetric::ControllerPlaneswalkers => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Planeswalker)
            })
        }
        LandCountMetric::ControllerEquipment => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                has_subtype_label(&facts.subtypes, "equipment")
            })
        }
        LandCountMetric::OpponentLands => {
            let mut count = 0i64;
            for card in state.battlefield() {
                let reference = card.reference();
                if reference == entering || card.phased_out {
                    continue;
                }
                let Some(facts) = current_characteristics(state, catalog, reference)
                    .map_err(EventError::Dependency)?
                else {
                    continue;
                };
                if facts.controller != controller
                    && state.player(facts.controller)?.in_game
                    && facts.has_type(CardType::Land)
                {
                    count = count
                        .checked_add(1)
                        .ok_or(EventError::Invalid("opponent land count overflow"))?;
                }
            }
            Ok(count)
        }
        LandCountMetric::MinimumPlayerLife => state
            .players()
            .iter()
            .filter(|player| player.in_game)
            .map(|player| i64::from(player.life))
            .min()
            .ok_or(EventError::Invalid(
                "minimum life entry condition requires a live player",
            )),
        LandCountMetric::ControllerActiveTurnNumber => {
            if state.active_player() != controller {
                Ok(0)
            } else {
                i64::try_from(state.player(controller)?.turns_begun)
                    .map_err(|_| EventError::Invalid("controller turn count overflow"))
            }
        }
        LandCountMetric::ControllerIsActive => Ok(i64::from(state.active_player() == controller)),
    }
}

pub(super) fn modify_entry_counter_amount(
    amount: u32,
    multiplier: u32,
    additional: i32,
    halve_round_down: bool,
) -> Result<u32, EventError> {
    if amount == 0 {
        return Ok(0);
    }
    if halve_round_down {
        if multiplier != 1 || additional != 0 {
            return Err(EventError::Invalid(
                "halving counter replacement cannot also scale or add counters",
            ));
        }
        return Ok(amount / 2);
    }
    let scaled = i64::from(amount)
        .checked_mul(i64::from(multiplier))
        .and_then(|value| value.checked_add(i64::from(additional)))
        .ok_or(EventError::Invalid("modified entry counter amount overflow"))?;
    if scaled <= 0 {
        return Ok(0);
    }
    u32::try_from(scaled).map_err(|_| EventError::Invalid("modified entry counter amount overflow"))
}

fn matches_entry_counter_modifier_def(
    condition: &CounterReplacementCondition,
    source: ObjectRef,
    source_controller: SeatId,
    target: ObjectRef,
    target_controller: SeatId,
    target_definition: &CardDefinition,
    counter: CounterKind,
    placing_player: SeatId,
) -> Result<bool, EventError> {
    if !condition
        .target_kinds
        .contains(&EntryCounterTargetKind::Permanent)
    {
        return Ok(false);
    }
    if (condition.exclude_source && target == source)
        || (condition.only_source && target != source)
    {
        return Ok(false);
    }
    match condition.placing_player_relation {
        EntryCounterRelation::Any => {}
        EntryCounterRelation::SourceController if placing_player == source_controller => {}
        EntryCounterRelation::Opponent if placing_player != source_controller => {}
        _ => return Ok(false),
    }
    match condition.target_controller_relation {
        EntryCounterRelation::Any => {}
        EntryCounterRelation::SourceController if target_controller == source_controller => {}
        EntryCounterRelation::Opponent if target_controller != source_controller => {}
        _ => return Ok(false),
    }
    if !condition.counter_names.is_empty() && !condition.counter_names.contains(&counter) {
        return Ok(false);
    }
    if !condition
        .target_types_all
        .iter()
        .all(|label| definition_matches_type_label(target_definition, label))
    {
        return Ok(false);
    }
    if !condition.target_types_any.is_empty()
        && !condition
            .target_types_any
            .iter()
            .any(|label| definition_matches_type_label(target_definition, label))
    {
        return Ok(false);
    }
    if condition.effect_scope == EntryCounterEffectScope::EffectOnly {
        return Err(EventError::Unsupported(
            "effect-scoped entry counter modifier requires explicit effect provenance on ZoneProposal",
        ));
    }
    Ok(true)
}

fn apply_battlefield_entry_counter_modifiers(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    entering_definition: &CardDefinition,
    plan: &mut EntryPlan,
) -> Result<(), EventError> {
    let mut modifiers = Vec::new();
    for card in state.battlefield() {
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        if !state.player(card.controller)?.in_game {
            continue;
        }
        let source_definition_id = state
            .copied_token_form(reference)
            .map_or(&card.definition, |form| &form.definition);
        let source_definition = catalog.card(source_definition_id).ok_or(EventError::Invalid(
            "entry counter modifier source has no loaded definition",
        ))?;
        for ability in &source_definition.abilities {
            let AbilityKind::Entry {
                rule:
                    EntryRule::ModifiesEntryCounters {
                        condition,
                        multiplier,
                        additional,
                        halve_round_down,
                    },
            } = &ability.kind
            else {
                continue;
            };
            condition.validate().map_err(EventError::Dependency)?;
            modifiers.push((
                reference,
                card.controller,
                condition,
                *multiplier,
                *additional,
                *halve_round_down,
            ));
        }
    }
    if modifiers.is_empty() {
        return Ok(());
    }
    let mut modified = false;
    for slot in [&mut plan.counters, &mut plan.keyword_counter] {
        let Some(entry) = *slot else {
            continue;
        };
        let mut matching = Vec::new();
        for &(source, source_controller, condition, multiplier, additional, halve_round_down) in
            &modifiers
        {
            if matches_entry_counter_modifier_def(
                condition,
                source,
                source_controller,
                entering,
                controller,
                entering_definition,
                entry.kind,
                controller,
            )? {
                matching.push((multiplier, additional, halve_round_down));
            }
        }
        match matching.as_slice() {
            [] => {}
            &[(multiplier, additional, halve_round_down)] => {
                let updated = modify_entry_counter_amount(
                    entry.amount,
                    multiplier,
                    additional,
                    halve_round_down,
                )?;
                *slot = (updated > 0).then_some(EntryCounters {
                    kind: entry.kind,
                    amount: updated,
                });
                modified = true;
            }
            _ => {
                return Err(EventError::Unsupported(
                    "multiple applicable entry counter modifiers require CR 616 player-ordered choice in events/zone.rs",
                ));
            }
        }
    }
    if modified {
        plan.extended = true;
    }
    Ok(())
}

impl EntryPlan {
    #[allow(dead_code)]
    pub(super) fn keyword_counter(&self) -> Option<EntryCounters> {
        self.keyword_counter
    }

    pub(super) fn choices(
        &self,
        paid_this_batch: u32,
    ) -> impl Iterator<Item = (&AbilityId, ZoneChoiceKind)> {
        let life = self
            .life
            .iter()
            .filter(move |life| {
                i64::from(life.before) - i64::from(paid_this_batch) >= i64::from(life.amount)
            })
            .map(|life| {
                (
                    &life.ability,
                    ZoneChoiceKind::EntryPayLife {
                        amount: life.amount,
                    },
                )
            });
        let color = self.color.iter().map(|ability| {
            (
                ability,
                ZoneChoiceKind::EntryColor {
                    colors: ENTRY_COLORS,
                },
            )
        });
        let creature_type = self.creature_type.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryCreatureType {
                    options: option.options.clone(),
                },
            )
        });
        let player = self.player.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryPlayer {
                    candidates: option.candidates.clone(),
                },
            )
        });
        let opponent = self.opponent.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryOpponent {
                    candidates: option.candidates.clone(),
                },
            )
        });
        let siege_mode = self
            .siege_mode
            .iter()
            .map(|ability| (ability, ZoneChoiceKind::EntrySiegeMode));
        let reveal_hand = self.reveal_hand.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::RevealFromHand {
                    candidates: option.candidates.clone(),
                },
            )
        });
        life.chain(color)
            .chain(creature_type)
            .chain(player)
            .chain(opponent)
            .chain(siege_mode)
            .chain(reveal_hand)
    }

    pub(super) fn result(
        &self,
        selections: impl IntoIterator<Item = ZoneSelection>,
    ) -> Result<EntryResult, EventError> {
        let mut life = None;
        let mut color = None;
        let mut creature_type = None;
        let mut player = None;
        let mut opponent = None;
        let mut siege_mode = None;
        let mut revealed_card = None;
        let mut reveal_answered = false;
        for selection in selections {
            match selection {
                ZoneSelection::PayLife if self.life.is_some() && life.is_none() => {
                    life = Some(true)
                }
                ZoneSelection::EnterTapped if self.life.is_some() && life.is_none() => {
                    life = Some(false)
                }
                ZoneSelection::ChooseColor { color: value }
                    if self.color.is_some() && color.is_none() && ENTRY_COLORS.contains(&value) =>
                {
                    color = Some(value);
                }
                ZoneSelection::ChooseCreatureType {
                    creature_type: value,
                } if creature_type.is_none() => {
                    let Some(option) = &self.creature_type else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    let normalized = value.trim();
                    if normalized.is_empty()
                        || normalized.chars().count() > 256
                        || normalized.chars().any(char::is_control)
                        || (!option.options.is_empty()
                            && !option
                                .options
                                .iter()
                                .any(|allowed| allowed.eq_ignore_ascii_case(normalized)))
                    {
                        return Err(EventError::Invalid(
                            "entry creature type is outside the admitted choice",
                        ));
                    }
                    creature_type = Some(normalized.to_owned());
                }
                ZoneSelection::ChoosePlayer { seat } if player.is_none() => {
                    let Some(option) = &self.player else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    if !option.candidates.contains(&seat) {
                        return Err(EventError::Invalid(
                            "entry player is outside the live choice domain",
                        ));
                    }
                    player = Some(seat);
                }
                ZoneSelection::ChooseOpponent { seat } if opponent.is_none() => {
                    let Some(option) = &self.opponent else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    if !option.candidates.contains(&seat) {
                        return Err(EventError::Invalid(
                            "entry opponent is outside the live choice domain",
                        ));
                    }
                    opponent = Some(seat);
                }
                ZoneSelection::ChooseSiegeMode { mode }
                    if self.siege_mode.is_some() && siege_mode.is_none() =>
                {
                    siege_mode = Some(mode);
                }
                ZoneSelection::RevealFromHand { object } if !reveal_answered => {
                    let Some(option) = &self.reveal_hand else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    if let Some(card) = object
                        && !option.candidates.contains(&card)
                    {
                        return Err(EventError::Invalid(
                            "revealed hand card is outside the admitted reveal domain",
                        ));
                    }
                    revealed_card = object;
                    reveal_answered = true;
                }
                _ => {
                    return Err(EventError::Invalid(
                        "entry answer does not match an authored rule",
                    ));
                }
            }
        }
        if self.color.is_some() && color.is_none() {
            return Err(EventError::Invalid("entry color is missing"));
        }
        if self.creature_type.is_some() && creature_type.is_none() {
            return Err(EventError::Invalid("entry creature type is missing"));
        }
        if self.player.is_some() && player.is_none() {
            return Err(EventError::Invalid("entry player choice is missing"));
        }
        if self.opponent.is_some() && opponent.is_none() {
            return Err(EventError::Invalid("entry opponent choice is missing"));
        }
        if self.siege_mode.is_some() && siege_mode.is_none() {
            return Err(EventError::Invalid("entry siege mode is missing"));
        }
        if self.reveal_hand.is_some() && !reveal_answered {
            return Err(EventError::Invalid("entry hand reveal choice is missing"));
        }
        let life_paid = self
            .life
            .as_ref()
            .filter(|_| life == Some(true))
            .map_or(0, |life| life.amount);
        Ok(EntryResult {
            tapped: self.tapped
                || (self.life.is_some() && life_paid == 0)
                || (self.reveal_hand.is_some() && revealed_card.is_none()),
            counters: self.counters,
            keyword_counter: self.keyword_counter,
            color,
            creature_type,
            player,
            opponent,
            siege_mode,
            revealed_card,
            life_paid,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn sample_proposal(
        owner: SeatId,
        origin: Zone,
        destination: Zone,
        discard_actor: Option<SeatId>,
    ) -> ZoneProposal {
        ZoneProposal {
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            origin,
            owner,
            destination,
            controller: None,
            discard_actor,
        }
    }

    fn sample_departure(
        owner: SeatId,
        origin: Zone,
        discard_actor: Option<SeatId>,
    ) -> ZoneDeparture {
        ZoneDeparture {
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            origin,
            definition: "test-card".into(),
            owner,
            controller: owner,
            physical: None,
            commander: None,
            discard_actor,
        }
    }

    fn sample_plan(controller: SeatId) -> EntryPlan {
        EntryPlan {
            subject: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            controller,
            tapped: false,
            counters: None,
            keyword_counter: None,
            life: None,
            color: None,
            creature_type: None,
            player: None,
            opponent: None,
            siege_mode: None,
            reveal_hand: None,
            extended: true,
        }
    }

    #[test]
    fn discard_origin_validation_agrees_with_zone_discard_actor() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let missing_msg = "missing discard_actor";

        let hand_none_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, None);
        let hand_none_dep = sample_departure(a, Zone::Hand, None);
        assert!(matches!(
            validate_discard_origin(&hand_none_prop, &hand_none_dep, missing_msg),
            Err(EventError::Unsupported(_))
        ));

        let hand_mismatch_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, Some(a));
        let hand_mismatch_dep = sample_departure(a, Zone::Hand, Some(b));
        assert!(matches!(
            validate_discard_origin(&hand_mismatch_prop, &hand_mismatch_dep, missing_msg),
            Err(EventError::Invalid(_))
        ));

        let wrong_owner_prop = sample_proposal(b, Zone::Hand, Zone::Battlefield, Some(b));
        assert!(matches!(
            validate_discard_origin(&wrong_owner_prop, &hand_mismatch_dep, missing_msg),
            Err(EventError::Invalid(_))
        ));

        let opp_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, None);
        let opp_dep = sample_departure(a, Zone::Hand, Some(b));
        assert_eq!(
            validate_discard_origin(&opp_prop, &opp_dep, missing_msg).unwrap(),
            Some(b)
        );
        assert!(opp_dep.is_opponent_discard());

        let self_dep = sample_departure(a, Zone::Hand, Some(a));
        assert!(!self_dep.is_opponent_discard());
        assert_eq!(
            validate_discard_origin(&hand_none_prop, &self_dep, missing_msg).unwrap(),
            Some(a)
        );

        let stack_prop = sample_proposal(a, Zone::Stack, Zone::Battlefield, None);
        let stack_dep = sample_departure(a, Zone::Stack, None);
        assert_eq!(
            validate_discard_origin(&stack_prop, &stack_dep, missing_msg).unwrap(),
            None
        );
    }

    #[test]
    fn merge_counter_slot_combines_same_kind_and_rejects_third_kind() {
        let mut plan = sample_plan(SeatId(0));
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 1,
            },
        )
        .unwrap();
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            },
        )
        .unwrap();
        assert_eq!(
            plan.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 3,
            })
        );
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::Loyalty,
                amount: 4,
            },
        )
        .unwrap();
        assert_eq!(
            plan.keyword_counter,
            Some(EntryCounters {
                kind: CounterKind::Loyalty,
                amount: 4,
            })
        );
        assert!(matches!(
            push_planned_counter(
                &mut plan,
                EntryCounters {
                    kind: CounterKind::Charge,
                    amount: 1,
                },
            ),
            Err(EventError::Unsupported(_))
        ));
    }

    #[test]
    fn shockland_life_choice_and_choose_color_enforced() {
        let mut shock = sample_plan(SeatId(0));
        shock.life = Some(LifeOption {
            ability: "shock".into(),
            amount: 2,
            before: 1,
        });
        // Insufficient life hides the pay-life option and enters tapped.
        assert_eq!(shock.choices(0).count(), 0);
        assert!(shock.result([]).unwrap().tapped);
        assert_eq!(shock.result([]).unwrap().life_paid, 0);

        shock.life.as_mut().unwrap().before = 2;
        assert_eq!(shock.choices(0).count(), 1);
        let paid = shock.result([ZoneSelection::PayLife]).unwrap();
        assert!(!paid.tapped);
        assert_eq!(paid.life_paid, 2);
        let tapped = shock.result([ZoneSelection::EnterTapped]).unwrap();
        assert!(tapped.tapped);
        assert_eq!(tapped.life_paid, 0);
        // Prior life already spent in the same batch hides the second shock payment.
        assert_eq!(shock.choices(1).count(), 0);

        let mut colored = sample_plan(SeatId(0));
        colored.color = Some("choose_color".into());
        assert!(colored.result([]).is_err());
        assert!(
            colored
                .result([ZoneSelection::ChooseColor {
                    color: ManaColor::Colorless
                }])
                .is_err()
        );
        assert_eq!(
            colored
                .result([ZoneSelection::ChooseColor {
                    color: ManaColor::Green
                }])
                .unwrap()
                .color,
            Some(ManaColor::Green)
        );
    }

    #[test]
    fn entry_counter_modifier_math_matches_cr614_and_fails_closed() {
        assert_eq!(modify_entry_counter_amount(0, 2, 1, false).unwrap(), 0);
        assert_eq!(modify_entry_counter_amount(1, 1, 1, false).unwrap(), 2);
        assert_eq!(modify_entry_counter_amount(3, 2, 0, false).unwrap(), 6);
        assert_eq!(modify_entry_counter_amount(3, 1, 0, true).unwrap(), 1);
        assert_eq!(modify_entry_counter_amount(1, 1, 0, true).unwrap(), 0);
        assert_eq!(modify_entry_counter_amount(1, 1, -1, false).unwrap(), 0);
        assert!(modify_entry_counter_amount(u32::MAX, 2, 0, false).is_err());
        assert!(modify_entry_counter_amount(2, 2, 0, true).is_err());
    }
}
