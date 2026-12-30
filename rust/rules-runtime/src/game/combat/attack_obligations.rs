//! Exact combat-start receipts and obligations for created attackers.

use super::{AttackRecipient, CombatError, invalid_selection, invalid_state};
use super::constraints::{Edge, Requirement};
use serde::{Deserialize, Serialize};
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::events::{self, EventId, EventKind};
use crate::game::layers::{Modifier, add_until_end_of_turn_set};
use crate::game::scheduler::{SchedulerEvent, Step, turn};
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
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
    add_until_end_of_turn_set(
        state,
        catalog,
        recipients,
        Modifier {
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Haste],
        },
    )?;
    events::emit_caused(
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
pub(super) fn required_attack_is_satisfied(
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

/// One resolving requirement for either a stated blocker or any legal
/// blocker of this exact attacker, within this actual combat.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockingRequirement {
    pub cause: EventId,
    pub member: u16,
    pub attacker: ObjectRef,
    pub blocker: Option<ObjectRef>,
}

impl BlockingRequirement {
    pub fn objective(
        self,
        legal: impl IntoIterator<Item = Edge<ObjectRef>>,
    ) -> Requirement<ObjectRef> {
        Requirement {
            acceptable: legal
                .into_iter()
                .filter(|edge| {
                    edge.opponent == self.attacker
                        && self.blocker.is_none_or(|blocker| edge.source == blocker)
                })
                .collect(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
    use crate::game::state::ObjectId;

    #[test]
    fn only_required_members_of_the_current_legal_domain_are_mandatory() {
        let token = ObjectRef {
            id: ObjectId(1),
            incarnation: 5,
        };
        let old = ObjectRef {
            incarnation: 4,
            ..token
        };
        assert!(required_attack_is_satisfied([], &BTreeSet::new()).is_ok());
        assert!(required_attack_is_satisfied([token], &BTreeSet::from([old])).is_err());
        assert!(required_attack_is_satisfied([token], &BTreeSet::from([token])).is_ok());
    }

    #[test]
    fn a_goaded_creature_attacking_a_battle_does_not_attest_a_player_attack() {
        let source = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let battle = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(2),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(2),
        });
        let choices = [
            AttackRecipient::Player(SeatId(1)),
            AttackRecipient::Player(SeatId(2)),
            battle,
        ];
        let debts = attack_objective(source, &choices, [AttackDuty::GoadedBy(SeatId(1))]);
        assert_eq!(debts[0].acceptable.len(), 3);
        assert_eq!(
            debts[1]
                .acceptable
                .iter()
                .map(|edge| edge.opponent)
                .collect::<Vec<_>>(),
            [AttackRecipient::Player(SeatId(2))]
        );
    }
}
