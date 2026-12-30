//! Immutable entry-time facts for the existing zone transaction.

use super::EventError;
use super::zone::{
    ZoneChoiceKind, ZoneDeparture, ZoneProposal, ZoneSelection, madness_discard_redirect,
};
use super::{EventKind, event_at};
use crate::game::artifacts::cost::{KickerEntryCounterSpec, PaidCostReceipt};
use crate::game::artifacts::entry::{
    BasicLandType, EntryRule, compute_dynamic_entry_amount, kicker_entry_keyword_counter,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, ObjectRead};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, CounterKind,
    ManaColor,
};
use crate::game::layers::{
    MatchContext, ReadStage, current_characteristics, read_quantity_wide,
};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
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
pub(super) struct EntryPlan {
    pub subject: ObjectRef,
    pub controller: SeatId,
    tapped: bool,
    counters: Option<EntryCounters>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    keyword_counter: Option<EntryCounters>,
    life: Option<LifeOption>,
    color: Option<AbilityId>,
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

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) struct EntryResult {
    pub tapped: bool,
    pub counters: Option<EntryCounters>,
    #[allow(dead_code)]
    pub keyword_counter: Option<EntryCounters>,
    pub color: Option<ManaColor>,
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
        extended: false,
    };
    let mut has_tap_rule = false;
    let mut has_counter_rule = false;
    let mut has_intrinsic_rule = false;
    for ability in &definition.abilities {
        let AbilityKind::Entry { rule } = &ability.kind else {
            continue;
        };
        rule.validate().map_err(EventError::Dependency)?;
        if matches!(
            rule,
            EntryRule::Tapped
                | EntryRule::TappedUnlessLifePaid { .. }
                | EntryRule::TappedUnlessControlledBasicType { .. }
        ) {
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
                    "madness discard replacement requires events/zone.rs discard-to-exile wiring",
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
            EntryRule::ChooseColor | EntryRule::ChooseSiegeMode => {
                return Err(EventError::Unsupported(
                    "competing entry designation rules",
                ));
            }
        }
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

fn controls_matching_land(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    types: &[BasicLandType; 2],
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
            && types.iter().any(|kind| {
                facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(kind.as_str()))
            })
        {
            return Ok(true);
        }
    }
    Ok(false)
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
        self.life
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
            })
            .chain(self.color.iter().map(|ability| {
                (
                    ability,
                    ZoneChoiceKind::EntryColor {
                        colors: ENTRY_COLORS,
                    },
                )
            }))
    }

    pub(super) fn result(
        &self,
        selections: impl IntoIterator<Item = ZoneSelection>,
    ) -> Result<EntryResult, EventError> {
        let mut life = None;
        let mut color = None;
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
        let life_paid = self
            .life
            .as_ref()
            .filter(|_| life == Some(true))
            .map_or(0, |life| life.amount);
        Ok(EntryResult {
            tapped: self.tapped || (self.life.is_some() && life_paid == 0),
            counters: self.counters,
            keyword_counter: self.keyword_counter,
            color,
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
}
