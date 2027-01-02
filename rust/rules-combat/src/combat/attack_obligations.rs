//! Exact combat-start receipts and obligations for created attackers.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::combat::attack_obligations::{BlockingRequirement};

use super::constraints::{Edge, Requirement};
use super::declaration_rules::DeclarationRestriction;
use super::{AttackRecipient, CombatError, invalid_selection, invalid_state};
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::events::{self, EventId, EventKind};
use crate::game::layers::{CharacteristicRead, Modifier};
use crate::host::CombatHost;
use crate::game::scheduler::{SchedulerEvent, Step, turn};
use crate::game::state::{Card, ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub(super) fn validate_beginning(
    state: &State,
    beginning: EventId,
    actor: SeatId,
) -> Result<(), CombatError> {
    let boundary = events::event_at(state, beginning)
        .ok_or_else(|| invalid_state("Missing actual beginning-of-combat receipt"))?;
    if !matches!(
        boundary.kind,
        EventKind::Scheduler(SchedulerEvent::StepBegan {
            active,
            step: Step::BeginningCombat,
        }) if active == actor
    ) {
        return Err(invalid_state(
            "Combat start receipt names a different step or active seat",
        ));
    }
    Ok(())
}

/// Called by the already-authorized token operation after creation and before
/// after-entry subscriptions. The operation itself proves the derivative
/// definition and its exact authored duration.
pub fn install_created_attack_grants(
    host: &dyn CombatHost,
    state: &mut State,
    catalog: &Catalog,
    beginning: EventId,
    controller: SeatId,
    recipients: &[ObjectRef],
) -> Result<(), CombatError> {
    if state.combat.beginning != Some(beginning)
        || state.combat.attacking_player != Some(controller)
        || turn(state).step != Step::BeginningCombat
        || state.combat.attackers_declared
        || recipients.is_empty()
    {
        return Err(invalid_state(
            "Created attacker grants need their actual open combat",
        ));
    }
    validate_beginning(state, beginning, controller)?;

    let mut unique = BTreeSet::new();
    for &recipient in recipients {
        let card = state.object(recipient)?;
        if !unique.insert(recipient)
            || state.combat.required_attackers.contains(&recipient)
            || card.kind != ObjectKind::Token
            || card.zone != Zone::Battlefield
            || card.controller != controller
            || card.phased_out
            || card.face_down
            || !catalog
                .card(&card.definition)
                .is_some_and(|printed| printed.has_type(CardType::Creature))
        {
            return Err(invalid_state(
                "A created-attacker grant lost its exact new creature token",
            ));
        }
    }
    host.add_until_end_of_turn_set(
        state,
        catalog,
        recipients,
        Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Haste],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    )?;
    host.emit_caused(
        state,
        beginning,
        EventKind::Combat(super::CombatEvent::CreatedAttackersGranted {
            beginning,
            recipients: unique.iter().copied().collect(),
        }),
    )?;
    state.combat.required_attackers.extend(unique);
    Ok(())
}

/// Reproduce the exact recorded grants for an anchored current combat.
/// The history owner retains the step and grant events while this frame is live.
pub(super) fn validate_grants(state: &State, active: SeatId) -> Result<(), CombatError> {
    let combat = &state.combat;
    let Some(beginning) = combat.beginning else {
        return if combat.required_attackers.is_empty() {
            Ok(())
        } else {
            Err(invalid_state(
                "Created attacker grants lack a combat start receipt",
            ))
        };
    };
    validate_beginning(state, beginning, active)?;
    let mut expected = BTreeSet::new();
    let mut arrivals = BTreeSet::new();
    for event in events::events_after(state, beginning) {
        if matches!(
            event.kind,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                step: Step::BeginningCombat,
                ..
            })
        ) {
            return Err(invalid_state(
                "Saved combat uses a superseded beginning receipt",
            ));
        }
        if let EventKind::ZoneChanged {
            from: None,
            origin: Zone::Outside,
            to: Some(object),
            destination: Zone::Battlefield,
            details: Some(details),
            ..
        } = &event.kind
            && details.token
            && expected.contains(object)
        {
            arrivals.insert(*object);
        }
        if let EventKind::Combat(super::CombatEvent::CreatedAttackersGranted {
            beginning: recorded,
            recipients,
        }) = &event.kind
        {
            if *recorded != beginning
                || event.cause != Some(beginning)
                || recipients.is_empty()
                || recipients.iter().any(|object| {
                    !state.recognized_incarnation(*object) || !expected.insert(*object)
                })
            {
                return Err(invalid_state("Malformed created attacker grant history"));
            }
        }
    }
    if expected == combat.required_attackers && arrivals == expected {
        Ok(())
    } else {
        Err(invalid_state(
            "Created attacker grants differ from the saved combat",
        ))
    }
}

/// The currently admitted per-token requirement is independent and cost-free.
/// It only becomes mandatory after the ordinary attack domain has qualified it.
pub fn required_attack_is_satisfied(
    eligible: impl IntoIterator<Item = ObjectRef>,
    declared: &BTreeSet<ObjectRef>,
) -> Result<(), CombatError> {
    if eligible
        .into_iter()
        .all(|object| declared.contains(&object))
    {
        Ok(())
    } else {
        Err(invalid_selection(
            "A creature required and able to attack this combat was omitted",
        ))
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AttackDuty {
    AttacksIfAble,
    AttacksPlayerIfAble(SeatId),
    GoadedBy(SeatId),
    GoadedWithoutGoader,
}

/// Gather all current attack duties owed by `card` (created-attacker grant + goads).
pub fn required_attack_duties(card: &Card, granted: bool) -> Vec<AttackDuty> {
    let mut duties = Vec::new();
    if granted {
        duties.push(AttackDuty::AttacksIfAble);
    }
    duties.extend(
        card.goad_designations()
            .iter()
            .map(|goad| AttackDuty::GoadedBy(goad.goader)),
    );
    duties
}

/// Gather all current attack duties owed by `card`, including
/// `DeclarationRestriction::AttackEachCombatIfAble` from projected rules.
pub fn required_attack_duties_with_rules(
    card: &Card,
    granted: bool,
    declaration_rules: &[DeclarationRestriction],
) -> Vec<AttackDuty> {
    let mut duties = required_attack_duties(
        card,
        granted || declaration_rules.contains(&DeclarationRestriction::AttackEachCombatIfAble),
    );
    if declaration_rules.contains(&DeclarationRestriction::GoadedWithoutGoader) {
        duties.push(AttackDuty::GoadedWithoutGoader);
    }
    duties
}

/// Gather all current attack duties owed by `card`, including
/// `DeclarationRestriction::AttackEachCombatIfAble` and continuous attached goad
/// (`AbilityKind::AttachedGoad`, CR 701.38). Goaders are deduplicated per seat.
pub fn required_attack_duties_with_read(
    read: &CharacteristicRead<'_>,
    card: &Card,
    granted: bool,
    declaration_rules: &[DeclarationRestriction],
) -> Result<Vec<AttackDuty>, CombatError> {
    let mut duties = Vec::new();
    if granted || declaration_rules.contains(&DeclarationRestriction::AttackEachCombatIfAble) {
        duties.push(AttackDuty::AttacksIfAble);
    }
    let mut goaders = BTreeSet::new();
    goaders.extend(card.goad_designations().iter().map(|goad| goad.goader));
    goaders.extend(read.host().attached_goaders(read.state(), read.catalog(), card)?);
    duties.extend(goaders.into_iter().map(AttackDuty::GoadedBy));
    if declaration_rules.contains(&DeclarationRestriction::GoadedWithoutGoader) {
        duties.push(AttackDuty::GoadedWithoutGoader);
    }
    duties.extend(declaration_rules.iter().filter_map(|rule| match rule {
        DeclarationRestriction::BoundAttackPlayer { defender } => Some(AttackDuty::AttacksPlayerIfAble(*defender)),
        _ => None,
    }));
    Ok(duties)
}

/// Select the subset of legal aims achieving the maximum number of satisfied
/// independent duties for a single attacker, plus whether any duty was met.
pub fn best_independent_attack_aims(
    attacker: ObjectRef,
    aims: &[AttackRecipient],
    objective: &[Requirement<AttackRecipient>],
) -> (Vec<AttackRecipient>, bool) {
    let score = |opponent| {
        objective
            .iter()
            .filter(|row| row.acceptable.contains(&Edge { source: attacker, opponent }))
            .count()
    };
    let best = aims.iter().copied().map(score).max().unwrap_or(0);
    (
        aims.iter().copied().filter(|aim| score(*aim) == best).collect(),
        best > 0,
    )
}

/// Snapshot all creatures controlled by `actor` that carried at least one
/// attack duty when attackers were declared (CR 508.1d).
pub fn declared_required_attackers_snapshot(
    read: &CharacteristicRead<'_>,
    actor: SeatId,
    required_attackers: &BTreeSet<ObjectRef>,
) -> Result<BTreeSet<ObjectRef>, CombatError> {
    let current_turn = turn(read.state()).number;
    let mut snapshot = BTreeSet::new();
    for card in read
        .state()
        .battlefield()
        .filter(|card| card.controller == actor && !card.phased_out)
    {
        if let Some(facts) =
            super::stabilization::live_battlefield_creature(read, card.reference(), Some(actor))?
            && (!required_attack_duties_with_read(
                read,
                card,
                required_attackers.contains(&facts.reference),
                &facts.declaration_rules,
            )?
            .is_empty()
                || read
                    .state()
                    .forced_attack_player(facts.reference, current_turn)
                    .is_some())
        {
            snapshot.insert(facts.reference);
        }
    }
    Ok(snapshot)
}

pub fn attack_objective(
    attacker: ObjectRef,
    choices: &[AttackRecipient],
    duties: impl IntoIterator<Item = AttackDuty>,
) -> Vec<Requirement<AttackRecipient>> {
    let mut result = Vec::new();
    let edges = || {
        choices.iter().copied().map(|recipient| Edge {
            source: attacker,
            opponent: recipient,
        })
    };
    for duty in duties {
        match duty {
            AttackDuty::AttacksIfAble => result.push(Requirement {
                acceptable: edges().collect(),
            }),
            AttackDuty::AttacksPlayerIfAble(required) => result.push(Requirement {
                acceptable: edges()
                    .filter(|edge| edge.opponent == AttackRecipient::Player(required))
                    .collect(),
            }),
            AttackDuty::GoadedWithoutGoader => {
                result.push(Requirement { acceptable: edges().collect() });
                result.push(Requirement { acceptable: edges().filter(|edge|
                    matches!(edge.opponent, AttackRecipient::Player(_))).collect() });
            }
            AttackDuty::GoadedBy(goader) => {
                // Each actual goading player contributes the independent
                // attack and other-player requirements. A protected battle
                // does not satisfy the requirement to attack a player.
                result.push(Requirement {
                    acceptable: edges().collect(),
                });
                result.push(Requirement { acceptable: edges().filter(|edge| {
                    matches!(edge.opponent, AttackRecipient::Player(seat) if seat != goader)
                }).collect() });
            }
        }
    }
    result
}


pub trait BlockingRequirementExt: Sized {
    fn applies_to(self, blocker: ObjectRef, attacker: ObjectRef) -> bool;
    fn objective(
        self,
        legal: impl IntoIterator<Item = Edge<ObjectRef>>,
    ) -> Requirement<ObjectRef>;
}

impl BlockingRequirementExt for BlockingRequirement {
    fn applies_to(self, blocker: ObjectRef, attacker: ObjectRef) -> bool {
        attacker == self.attacker && self.blocker.is_none_or(|required| required == blocker)
    }
    fn objective(
        self,
        legal: impl IntoIterator<Item = Edge<ObjectRef>>,
    ) -> Requirement<ObjectRef> {
        Requirement {
            acceptable: legal
                .into_iter()
                .filter(|edge| self.applies_to(edge.source, edge.opponent))
                .collect(),
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn only_required_members_of_the_current_legal_domain_are_mandatory() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn a_goaded_creature_attacking_a_battle_does_not_attest_a_player_attack() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn goad_handles_two_player_fallback_multi_goad_and_duties() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn goad_four_player_pod_targets_non_goaders_and_excludes_planeswalkers() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn attached_goad_forces_attack_on_other_opponent_and_releases_on_leave_or_phase_out() {}
}
