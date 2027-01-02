pub use np_rules_state_data::sba::choices::{
    CommanderZoneDecision, SbaChoice, SbaContinuation, SbaSelection,
};

use super::{Error, invalid_state, pass::PassBasis};
use np_rules_state_data::state::SeatId;

pub const CONTINUATION_VERSION: u16 = 1;

pub trait SbaChoiceExt: Sized {
    fn actor(&self) -> SeatId;
    fn accepts(&self, response: &SbaSelection) -> bool;
}

impl SbaChoiceExt for SbaChoice {
    fn actor(&self) -> SeatId {
        match self {
            Self::Legend { controller, .. } => *controller,
            Self::Commander(decision) => decision.owner,
            Self::BattleProtector { controller, .. } => *controller,
        }
    }
    fn accepts(&self, response: &SbaSelection) -> bool {
        match (self, response) {
            (Self::Legend { candidates, .. }, SbaSelection::KeepLegend { object }) => {
                candidates.len() >= 2 && candidates.contains(object)
            }
            (Self::Commander(_), SbaSelection::CommanderZone { .. }) => true,
            (
                Self::BattleProtector { options, .. },
                SbaSelection::BattleProtector { protector },
            ) => options.contains(protector),
            _ => false,
        }
    }
}

pub fn validate_prefix(basis: &PassBasis, accepted: &[SbaSelection]) -> Result<(), Error> {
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
