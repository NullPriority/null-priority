use super::{Error, invalid_state, pass::PassBasis};
use crate::game::state::{ObjectRef, SeatId};
use serde::{Deserialize, Serialize};

pub(super) const CONTINUATION_VERSION: u16 = 1;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CommanderZoneDecision {
    pub owner: SeatId,
    pub object: ObjectRef,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum SbaChoice {
    Legend {
        controller: SeatId,
        candidates: Vec<ObjectRef>,
    },
    Commander(CommanderZoneDecision),
    BattleProtector {
        controller: SeatId,
        object: ObjectRef,
        options: Vec<SeatId>,
    },
}

impl SbaChoice {
    pub fn actor(&self) -> SeatId {
        match self {
            Self::Legend { controller, .. } => *controller,
            Self::Commander(decision) => decision.owner,
            Self::BattleProtector { controller, .. } => *controller,
        }
    }

    pub(super) fn accepts(&self, response: &SbaSelection) -> bool {
        match (self, response) {
            (Self::Legend { candidates, .. }, SbaSelection::KeepLegend { object }) => {
                candidates.len() >= 2 && candidates.contains(object)
            }
            (Self::Commander(_), SbaSelection::CommanderZone { .. }) => true,
            (Self::BattleProtector { options, .. }, SbaSelection::BattleProtector { protector }) => {
                options.contains(protector)
            }
            _ => false,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum SbaSelection {
    KeepLegend { object: ObjectRef },
    CommanderZone { move_to_command: bool },
    BattleProtector { protector: SeatId },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SbaContinuation {
    pub(super) version: u16,
    pub(super) basis: PassBasis,
    pub(super) accepted: Vec<SbaSelection>,
    pub(super) pending: SbaChoice,
}

pub(super) fn validate_prefix(basis: &PassBasis, accepted: &[SbaSelection]) -> Result<(), Error> {
    if accepted.len() > basis.choices.len()
        || !basis
            .choices
            .iter()
            .zip(accepted)
            .all(|(choice, response)| choice.accepts(response))
    {
        return Err(invalid_state("State-based choice history is invalid"));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 0,
        }
    }

    #[test]
    fn legend_commander_and_battle_protector_choices_validate_selections() {
        let legend = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![obj(1), obj(2)],
        };
        assert_eq!(legend.actor(), SeatId(0));
        assert!(legend.accepts(&SbaSelection::KeepLegend { object: obj(1) }));
        assert!(legend.accepts(&SbaSelection::KeepLegend { object: obj(2) }));
        assert!(!legend.accepts(&SbaSelection::KeepLegend { object: obj(3) }));
        assert!(!legend.accepts(&SbaSelection::CommanderZone {
            move_to_command: true,
        }));

        let singleton_legend = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![obj(1)],
        };
        assert!(!singleton_legend.accepts(&SbaSelection::KeepLegend { object: obj(1) }));

        let commander = SbaChoice::Commander(CommanderZoneDecision {
            owner: SeatId(1),
            object: obj(4),
        });
        assert_eq!(commander.actor(), SeatId(1));
        assert!(commander.accepts(&SbaSelection::CommanderZone {
            move_to_command: true,
        }));
        assert!(commander.accepts(&SbaSelection::CommanderZone {
            move_to_command: false,
        }));
        assert!(!commander.accepts(&SbaSelection::KeepLegend { object: obj(4) }));

        let protector = SbaChoice::BattleProtector {
            controller: SeatId(0),
            object: obj(5),
            options: vec![SeatId(1), SeatId(2)],
        };
        assert_eq!(protector.actor(), SeatId(0));
        assert!(protector.accepts(&SbaSelection::BattleProtector {
            protector: SeatId(1),
        }));
        assert!(!protector.accepts(&SbaSelection::BattleProtector {
            protector: SeatId(0),
        }));
    }
}
