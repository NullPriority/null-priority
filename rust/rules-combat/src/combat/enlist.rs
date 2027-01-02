//! CR 702.154. Offer and pay a distinct donor for each live, linked Enlist ability.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::combat::enlist::{EnlistReceipt};

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::{
    AttackOption, CombatError, CombatEvent, SlotInputs, declaration_slot_id, enlist_candidates,
    invalid_selection, invalid_state,
};
use crate::game::artifacts::{AbilityKind, CardType, Catalog, TriggerEvent};
use crate::game::events::{self, CommittedTapCause, EventId, EventKind, Timing};
use crate::game::layers::CharacteristicRead;
use crate::host::CombatHost;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Target};

#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub(super) struct EnlistChoice {
    attacker: ObjectRef,
    program: String,
    donor: ObjectRef,
}


#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub(super) struct EnlistPayment {
    choice: EnlistChoice,
    definition: String,
}

pub fn slot(attacker: ObjectRef, ordinal: usize) -> String {
    format!("enlist:{}:{ordinal}", declaration_slot_id(attacker))
}

fn linked_programs(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    attacker: ObjectRef,
) -> Result<Vec<String>, CombatError> {
    let Some(active) = host.active_source_abilities(state, catalog, attacker)? else {
        return Ok(Vec::new());
    };
    let mut result = Vec::new();
    for ability in &active.programs {
        if let AbilityKind::EnlistAsAttacks { linked_program } = &ability.kind
            && active.programs.iter().any(|child| {
                child.id == *linked_program
                    && matches!(&child.kind,
                AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if matches!(sub.timing, Timing::SelfEnlisted { reflexive: true }))
            })
        {
            result.push(linked_program.clone());
        }
    }
    result.sort_unstable();
    Ok(result)
}

pub(super) fn offer_slots(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    options: &[AttackOption],
) -> Result<Vec<ChoiceSlot>, CombatError> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let donors = enlist_candidates(host, catalog, state, actor, &BTreeSet::new())?;
    let mut slots = Vec::new();
    for option in options {
        let programs = linked_programs(host, catalog, state, option.attacker)?;
        for ordinal in 0..programs.len() {
            let donors = donors
                .iter()
                .copied()
                .filter(|donor| *donor != option.attacker)
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect::<Vec<_>>();
            if !donors.is_empty() {
                slots.push(ChoiceSlot {
                    id: slot(option.attacker, ordinal),
                    min: 0,
                    max: 1,
                    options: donors,
                });
            }
        }
    }
    Ok(slots)
}

pub(super) fn take_choices(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    options: &[AttackOption],
    inputs: &mut SlotInputs<'_>,
) -> Result<Vec<EnlistChoice>, CombatError> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let offered: BTreeSet<_> = offer_slots(host, catalog, state, actor, options)?
        .into_iter()
        .map(|slot| slot.id)
        .collect();
    let mut choices = Vec::new();
    for option in options {
        for (ordinal, program) in linked_programs(host, catalog, state, option.attacker)?
            .into_iter()
            .enumerate()
        {
            let id = slot(option.attacker, ordinal);
            if !offered.contains(&id) {
                continue;
            }
            let Some(values) = inputs.remove(id.as_str()) else {
                continue;
            };
            match values {
                [] => {}
                [
                    ChoiceValue::Target {
                        target: Target::Object { object },
                    },
                ] => choices.push(EnlistChoice {
                    attacker: option.attacker,
                    program,
                    donor: *object,
                }),
                _ => {
                    return Err(invalid_selection(
                        "Each Enlist instance needs one offered creature",
                    ));
                }
            }
        }
    }
    Ok(choices)
}

pub(super) fn prepare(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    attackers: &BTreeSet<ObjectRef>,
    choices: &[EnlistChoice],
) -> Result<Vec<EnlistPayment>, CombatError> {
    if choices.is_empty() {
        return Ok(Vec::new());
    }
    let donors: BTreeSet<_> = enlist_candidates(host, catalog, state, actor, attackers)?
        .into_iter()
        .collect();
    let mut available = donors;
    let mut paid = BTreeSet::new();
    let mut plan = Vec::with_capacity(choices.len());
    for choice in choices {
        if !attackers.contains(&choice.attacker)
            || !available.remove(&choice.donor)
            || !paid.insert((choice.attacker, choice.program.as_str()))
            || !linked_programs(host, catalog, state, choice.attacker)?.contains(&choice.program)
        {
            return Err(invalid_selection(
                "Enlist requires a current declared attacker and a distinct eligible nonattacker",
            ));
        }
        let active = host
            .active_source_abilities(state, catalog, choice.attacker)?
            .ok_or_else(|| invalid_state("Enlist lost its source before payment"))?;
        plan.push(EnlistPayment {
            choice: choice.clone(),
            definition: active.registry_owner,
        });
    }
    plan.sort_unstable();
    Ok(plan)
}

pub(super) fn pay(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    plan: &[EnlistPayment],
) -> Result<Vec<EventId>, CombatError> {
    if plan.is_empty() {
        return Ok(Vec::new());
    }
    let donors: Vec<_> = plan.iter().map(|payment| payment.choice.donor).collect();
    let taps = host.commit_ordinary_taps(
        state,
        catalog,
        &donors,
        true,
        CommittedTapCause::Enlist,
    )?;
    if taps.len() != donors.len() {
        return Err(invalid_state(
            "Every Enlist payment must commit its own tap",
        ));
    }
    Ok(taps)
}

pub(super) fn publish(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    controller: SeatId,
    plan: &[EnlistPayment],
    taps: Vec<EventId>,
) -> Result<(), CombatError> {
    if plan.is_empty() {
        return Ok(());
    }
    let declaration = state
        .combat
        .declaration
        .ok_or_else(|| invalid_state("Enlist needs an exact attack declaration"))?;
    for (payment, tap) in plan.iter().zip(taps) {
        let choice = &payment.choice;
        host.publish_enlisted(
            state,
            catalog,
            EnlistReceipt {
                definition: payment.definition.clone(),
                declaration,
                tap,
                controller,
                attacker: choice.attacker,
                donor: choice.donor,
                program: choice.program.clone(),
            },
        )?;
    }
    Ok(())
}

pub fn receipt_is_valid(state: &State, receipt: &EnlistReceipt) -> bool {
    let Some(attack_event) = events::event_at(state, receipt.declaration) else {
        return false;
    };
    let Some(tap_event) = events::event_at(state, receipt.tap) else {
        return false;
    };
    receipt.tap < receipt.declaration
        && receipt.attacker != receipt.donor
        && matches!(&attack_event.kind, EventKind::Combat(CombatEvent::AttackersDeclared { player, attackers, .. })
            if *player == receipt.controller
                && attackers.iter().any(|attack| attack.attacker == receipt.attacker)
                && attackers.iter().all(|attack| attack.attacker != receipt.donor))
        && matches!(&tap_event.kind, EventKind::TapChanged {
            before, tapped: true, cause: CommittedTapCause::Enlist, payment: None,
        } if before.reference == receipt.donor && before.controller == receipt.controller
            && before.zone == Zone::Battlefield && before.has_type(CardType::Creature))
}

pub fn validate_restored(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
) -> Result<(), CombatError> {
    let mut taps = BTreeSet::new();
    let mut instances = BTreeSet::new();
    let mut enlists = BTreeSet::new();
    for row in events::journal(state) {
        match &row.kind {
            EventKind::TapChanged {
                cause: CommittedTapCause::Enlist,
                ..
            } => {
                taps.insert(row.id);
            }
            EventKind::Combat(CombatEvent::Enlisted { receipt }) => {
                if catalog.schema_version() < 6
                    || row.cause != Some(receipt.declaration)
                    || receipt.declaration >= row.id
                    || !receipt_is_valid(state, receipt)
                    || !enlists.insert(receipt.tap)
                    || !instances.insert((
                        receipt.declaration,
                        receipt.attacker,
                        receipt.program.as_str(),
                    ))
                    || host
                        .bound_enlist_donor(
                            state,
                            catalog,
                            row.id,
                            receipt.attacker,
                            receipt.controller,
                            &receipt.definition,
                            &receipt.program,
                            true,
                        )
                        .is_none()
                {
                    return Err(invalid_state(
                        "Invalid Enlist declaration or payment receipt",
                    ));
                }
            }
            _ => {}
        }
    }
    if taps != enlists {
        return Err(invalid_state(
            "An Enlist tap has no unique committed declaration receipt",
        ));
    }
    Ok(())
}
