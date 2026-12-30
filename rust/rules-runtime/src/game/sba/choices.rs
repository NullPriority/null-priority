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
                candidates.contains(object)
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
